# Course isolation migration plan

> **Status:** **C1–C5**, **C7**, **C8**, **C9**, and **C10** are implemented.
> **C6** is closed: `LandmarkKind` is gone. Static landmarks spawn from
> `godot/kits/*.json` only; optional kit fields `spans_road`, `clearance_m`,
> and `pad_radius_m` drive spanning checks, corridor clearance, and level
> pads. `spawn_one` is kit-only; optional kit `ops` run through
> `world/landmarks/compose/kit_ops`. `./x course-check` treats pinned landmark ids as
> known only when they match a kit id or alias under `godot/kits/` (warn or
> fail under `--strict`). Folder-scanned JSON routes, including shipped
> built-in ids, use `CourseChoice::Custom` / `json_route(id)`; settings strings
> stay folder ids. Shipped `route.json` files carry pack metadata; the Rust
> compatibility table is gone. The default catalog inserts `catalog.builtin`
> packs from `godot/routes` by `catalog.order`. For JSON routes,
> `CourseChoice::theme_name`, `label`, `description`, `mood_name`, and
> `is_solitary` load the pack (`load_pack`); `debug_load_course` and
> `theme_stem_for_choice` resolve any route id via `prepare_road` /
> `load_pack`, not a fixed built-in id list. Ride-together payloads load
> route JSON by id. Authoring generators live under `courses/<id>/`.
> `play.rs` and `group.rs` use the C1 resolvers; `register_routes` skips ids
> already in the default catalog. `./x course-check --built-in` scans
> `godot/routes/`. Documented **C5** fallbacks that remain: `pp-theme`
> `NameDefaults` omission fills; lint missing-file cap
> `MISSING_THEME_MAX_STRAIGHT_M` (1500 m) when the theme file is missing. Intentional engine leftovers (not course-pack blockers):
> headless `include_str!` helpers in `builtin.rs`; `CourseOffer::PenguinPass` /
> `LonelyRoad` wire compatibility; Penguin Pass lap stat. Owner decisions
> landed (greenfield, no
> old-save compatibility): records keys are `route:{id}` (reverse appends
> `:rev`); Lonely Road `badge_id` is `lonely_road`; every-course `COURSES`
> includes all shipped loops plus generated presets.
> The world crate split in [world-building.md](world-building.md) may still
> be in progress. v1 `pp_routegen::generate` fingerprints and `chunk_seed`
> stay locked.

This document owns the step-by-step migration that moves handcrafted courses out
of closed `CourseChoice` enum arms, hardcoded registration lists, and
`course.name()` / `theme.name` branches in the engine. After the migration, a
course that stays inside existing themes, kit landmark ids, crossing styles,
and gallery kinds should touch only its course pack and course docs.
Game crates change when the engine gains a reusable capability.

Related specs (authoritative elsewhere):

- [course.md](course.md) — `route.json` schema, coordinate system, bike physics
- [course-design.md](course-design.md) — geometry, pacing, `./x course-check` gate
- [course-lessons.md](course-lessons.md) — retrospective lessons (especially §15)
- [world-building.md](world-building.md) — world stack, crate extraction
  (X1–X7), theme field proposal (W1–W2), biome kit checklist, change-isolation
  rules
- [route-generator.md](route-generator.md) — seeded routes and stable JSON
- [session.md](session.md) — settings course string, records keys
- [arcade.md](arcade.md) — badge ids including every-course
- [multiplayer.md](multiplayer.md) — ride-together course payload

**Grok execution:** Paste-ready agent briefs, wave schedule, and per-path file locks
live in [course-isolation-agents.md](course-isolation-agents.md). That doc owns C3 and
C5–C8 implementation splits; this doc keeps the C1–C10 concern list and compatibility
promises.

---

## Goal

When isolation is complete:

1. **Ship or revise a loop** by adding or editing `godot/routes/<id>/route.json`
   (and optional generator under `courses/<id>/`), updating
   [course.md](course.md) if the player-facing summary changes, and passing
   `./x course-check --strict` and `./x course-shots` when required by
   [course-design.md](course-design.md).
2. **Pick a biome** with an existing `godot/themes/<stem>.json` and existing
   landmark ids, or extend the theme/kit in an **engine slice** first (see C9).
3. **Never** add a new `CourseChoice` variant, a new `register_routes` ignore id,
   or a `if course.name() == …` / `if theme.name == …` branch for one course.

Headless tests and `Session` startup without Godot keep a path to load shipped
loops (today `Course::penguin_pass()` and siblings via `include_str!`; those
helpers may remain as thin loaders after C2–C3).

---

## Target boundary

| Layer | Course author touches | Engine owns |
| --- | --- | --- |
| **Course pack** | `godot/routes/<id>/route.json`; optional `courses/<id>/generate.rs` and `courses/<id>/*.rs`; course row in [course.md](course.md) | Parse rules, `Course::reversed`, lint, physics |
| **Theme JSON** | Choose `theme` stem on the route; optional new `godot/themes/<stem>.json` only after W1 fields exist and kits are listed in [assets.md](assets.md) | `pp-theme` schema and defaults; scatter/relief interpretation in `pp-view` / world crates |
| **Asset kit** | Pin existing `landmarks[].id` values; request new meshes via [blender-assets.md](blender-assets.md) / `tools/models/` (visual work: Gemini 4 Neon High) | `Catalog`, `godot/kits/<id>.json`, kit spawn path, shared `KitOp` interpreter in `world/landmarks/compose/` |
| **Rust engine** | Nothing for a course that reuses current primitives | Registration catalog, multiplayer wire, world bake, shared kit-`ops` interpreter |

---

## What `route.json` already owns

The horizontal path, grade profile, and most ride-facing metadata already live
on the route file. Full field tables and defaults are in [course.md](course.md)
(*Modular and custom routes*).

| Area | Fields (non-exhaustive) |
| --- | --- |
| Identity & copy | `name`, `description`, `closed`, `kind` |
| World selectors | `theme`, `mood`, `bots`, `horizon_bearing_rad`, `water_table_y` |
| Geometry & feel | `start`, `segments`, `grade` |
| Engineering | `crossings`, `surfaces`, `rivers`, `galleries`, `branch_roads` |
| Pacing & scenery | `zones`, `landmarks`, `named_segments` |

`pp-course` parses these into `Course` and `CourseMeta`. The course picker’s
`CourseOption` rows take **display name, description, theme, mood, and bots**
from the parsed `Course` for both built-ins (via `Course::penguin_pass()` etc.)
and custom rows (`option_from_course` in `course_sel.rs`).

---

## Current coupling inventory

### A. Registration and session coupling

C1–C3 and C5–C8 have landed. JSON routes, including shipped built-in ids,
share `CourseChoice::Custom` / `json_route(id)`. Remaining coupling in this
section is intentional leftovers listed below (headless loaders, multiplayer
wire variants, lap stat). `godot/routes/` holds the shipped
built-in folders (`penguin_pass`, `millbrook_crossing`, `redrock_caldera`, and
`lonely_road`).

| Mechanism | Location | Behaviour today |
| --- | --- | --- |
| JSON-route choice | `crates/pp-session/src/course_sel.rs` | Shipped built-in ids and other JSON routes use `CourseChoice::Custom` / `json_route(id)`; generated, trail, and endless stay separate |
| Settings serde | `course_sel.rs` `Serialize` / `from_toml` | Built-ins serialize as id strings (`"penguin_pass"`, …); unknown slugs become `Custom { id }` |
| Theme stem helper | `CourseChoice::theme_name()` | `Custom { id }` loads the pack and uses `course.theme()`; load failure falls back to `alpine`. Generated, trail, and endless use terrain presets |
| Labels | `CourseChoice::label()` | `Custom { id }` uses `course.name()` from `load_pack`; load failure → id with underscores to spaces |
| Picker blurbs (enum) | `CourseChoice::description()` | `Custom { id }` uses `course.description()` from `load_pack` (catalog rows still build from parsed `Course`) |
| Mood helper | `CourseChoice::mood_name()` | `Custom { id }` uses `course.mood()` from `load_pack`; load failure → `energetic` |
| Solitary flag | `CourseChoice::is_solitary()` | `Custom { id }` is solitary when `!course.bots()` from `load_pack`; Endless always solitary |
| Default catalog order | `default_choices()` | Generated presets plus built-ins from `catalog_packs()` inserted by each pack's `catalog.order` |
| Build geometry | `build_course()` | JSON routes scan `custom_routes`, then shipped `include_str!` helpers for built-in ids |
| Embedded JSON | `crates/pp-session/src/room.rs` | `include_str!` of each shipped `route.json` for multiplayer |
| Godot scan | `crates/pp-godot/src/routes.rs` `load_all()` | Scans `res://routes/` and `user://routes/`; user wins on id clash |
| Session filter | `Session::register_routes` in `session.rs` | **Skips** ids already in the default catalog; everything else lands in `custom_routes` |
| Catalog merge | `Session::course_catalog` | Shared default catalog; scanned extras with `catalog.builtin` insert by `catalog.order`; other registered routes append |
| Multiplayer payload | `session.rs` `course_payload()` | `CourseOffer::PenguinPass` / `LonelyRoad` with embedded JSON; Millbrook/Redrock as `CourseOffer::Custom { id }` |
| Records | `play.rs` via C1 `records_key_for` | `route:{id}` from pack metadata or default; `:rev` suffix when reversed; no bare-id compatibility shim |
| Arcade badge course id | `play.rs` via C1 `badge_id_for` | Route `badge_id` from pack metadata or route id default; Lonely Road → `lonely_road` (theme stem on the route stays `farmland`) |
| Fish / powerups seed | `play.rs` / `group.rs` via C1 `layout_seed_for` | Penguin 1, Lonely 2, Millbrook 3, Redrock 4; other ids → `fnv1a(id)` unless pack metadata overrides |
| Penguin Pass lap stat | `play.rs` | `penguin: true` only when `route_id` is `penguin_pass` |
| Headless loaders | `crates/pp-course/src/builtin.rs` | `Course::penguin_pass()` … `include_str!` each shipped JSON; tiny test loop in `pp_course::test_fixture` / crate tests only — not a `godot/routes` folder and not in the catalog |
| Course-check built-ins | `crates/pp-course/src/bin/pp-course-check.rs` | `--built-in` scans `godot/routes/` |
| Debug load | `crates/pp-godot/src/game.rs` `debug_load_course` | Any registered route id via `is_route_id`, `prepare_road`, and `load_choice`; otherwise terrain preset → generated row |
| Theme at load (Godot) | `game.rs` `theme_stem_for_choice` | JSON routes use the active session course, `prepare_road` on the choice, or `choice.theme_name()` (pack load for `Custom`) |
| Summary metrics labels | `crates/pp-view/src/shell/rows.rs` | `metrics_route_label` handles generated terrain ids, theme stems via theme pack `label`, and other route ids via `capitalize_words`; `metrics_record_base_name` maps `route:{id}` the same way |
| Every-course badge set | `crates/pp-arcade/src/profile.rs` `COURSES` | `penguin_pass`, `millbrook_crossing`, `redrock_caldera`, `lonely_road`, `flat`, `rolling`, `mountain`, `desert` |

**JSON routes after C3:** `crates/pp-godot/src/routes.rs` `load_all()` scans every
folder under `res://routes/` and `user://routes/`. `Game::ready` calls
`Session::register_routes(load_all())`, which skips ids already in the default
catalog and appends every other scan result to `custom_routes`.
`Session::course_catalog` keeps the default catalog from `default_choices()`.
A scanned extra with `catalog.builtin` inserts by `catalog.order`; other
registered routes append as `CourseChoice::Custom`.

A **new** folder `godot/routes/<id>/route.json` with a fresh id registers from
that scan. Set `theme` to an existing stem, pin existing landmark ids, and use
existing crossing/gallery kinds; the ride loads without a new enum variant.
With `catalog.builtin` and pack metadata on that file, the row inserts among
the shipped loops, records and layout seed follow C1 resolvers, and
`./x course-check --built-in` includes the folder. A user route that omits
those fields still appends after the default catalog and uses `route:{id}`
and `fnv1a(id)`.

**Picker display for Custom:** `CourseOption::name` is `course.name()` from JSON.
`CourseOption::description` is `course.description()` from JSON (non-empty when
the file sets `description`). `CourseOption::theme` is `course.theme()`.
`CourseChoice::label()` and `CourseChoice::description()` remain fallbacks for
HUD paths that still call them.

### B. World and theme coupling

| Mechanism | Location | Behaviour today |
| --- | --- | --- |
| Theme schema and load | `crates/pp-theme/`, `crates/pp-godot/src/theme.rs` | W1 blocks on `Theme`: `climate`, `ground_style`, `horizon` (`bearing_rad`, rings, hero), `water`, `audio`, `lint`, `atmosphere`, `landmarks`, `label`. Runtime read of `godot/themes/<stem>.json`. `NameDefaults` / `default_horizon_bearing_rad` still fill omissions by stem name. |
| Auto-landmark requests | `world/landmarks/requests.rs` `requests_for_theme` | Enabled `Theme.landmarks` rows become `LandmarkRequest`s; `kinds_for` removed |
| Landmark kits | `godot/kits/*.json`, `world/landmarks/compose/` | `spawn_one` loads kit props and runs optional `ops` via `kit_ops`; `spans_road`, `clearance_m`, and `pad_radius_m` on the kit drive spanning, clearance, and pads. Lint known ids come from kit ids and aliases only; unknown pinned id warns or fails under `--strict` (**C6** closed). |
| Shipped Penguin Pass pins | `godot/routes/penguin_pass/route.json` | Landmarks pin `village` and `hut`; terrain has no name-based fallbacks (**C7** done) |
| Horizon backdrop | `crates/pp-world-mesh/` horizon planner, upload | `Theme.horizon` drives kind, hero, rings, volcano flag, and default `bearing_rad`; not `theme.name` switches in `bake.rs` |
| Terrain shader / verge | `terrain.rs` | `Theme.ground_style` and related climate fields |
| Trail tint, loader, dock trees | `pp-world-mesh` upload/loader, `world/landmarks/` | Theme fields instead of closed `theme.name` branches (C5 coding) |
| Atmosphere particles | `pp-world/src/atmosphere.rs` | `look_for_theme(theme)` from `Theme.atmosphere`; stem-only callers resolve embedded theme JSON or `Theme::builtin()` when no file loads |
| Crowds wardrobe | `pp-place/src/crowds.rs` `CrowdClimate::for_theme` | `Theme.climate` + elevation |
| Ride ambience | `pp-view/src/sound/` `ambience_for_theme`, `game.rs` | `Theme.audio` selects the mix bed |
| Lint straight cap | `crates/pp-course/src/lint.rs` `biome_max_straight_m` | Reads `theme.lint.max_straight_m` from theme JSON; generic missing-file default (**C8** implemented) |

New meshes still flow through `tools/models/`, `godot/assets/manifests/`, and
[assets.md](assets.md). That is kit work, not course-pack work. UI look, images,
and 3D authoring slices use **Gemini 4 Neon High** per project rules.

---

## Compatibility promises

Later slices must preserve these behaviours unless the owner explicitly revises
them in [session.md](session.md), [arcade.md](arcade.md), or [multiplayer.md](multiplayer.md).

| Topic | Promise |
| --- | --- |
| Settings strings | Saved built-in courses remain `penguin_pass`, `lonely_road`, `millbrook_crossing`, `redrock_caldera` |
| Records keys | `route:{id}` for all JSON routes (built-ins and user); reverse append `:rev`; greenfield — no bare-id legacy shim |
| Badge course id | Pack `badge_id` or route id default; Lonely Road `badge_id` → `lonely_road` (theme stem `farmland` is unrelated) |
| Layout / group seed | Penguin 1, Lonely 2, Millbrook 3, Redrock 4; Custom → `fnv1a(id)` |
| Every-course badge | `COURSES` is `penguin_pass`, `millbrook_crossing`, `redrock_caldera`, `lonely_road`, `flat`, `rolling`, `mountain`, `desert`; custom route ids are remembered but do not count toward the badge |
| `CourseOffer` order | Postcard variant order: `PenguinPass`, `LonelyRoad`, `Custom`, `Generated` — **do not reorder**; map legacy dedicated variants to ids on the wire without changing discriminants |
| Shipped JSON | `godot/routes/*/route.json` changes only when a course task intentionally regenerates; shipped built-ins carry pack metadata in JSON |
| Pack metadata defaulting | Optional fields on `route.json`; explicit keys win. Omitted fields use generic user-route defaults (`route:{id}`, `fnv1a(id)`, `badge_id` = id) unless the file sets them |
| Generator v1 | `pp_routegen::generate` fingerprints for existing seeds stay locked |
| Chunks | `chunk_seed` contract stays locked |
| Default course | Missing or invalid settings course → Penguin Pass |
| Headless load | Godot-free tests keep loading shipped loops without the Godot route scan |

### Pack-metadata defaulting (C1)

`CourseFile` in `crates/pp-course/src/parse.rs` uses
`#[serde(deny_unknown_fields)]`. C1 **must** add optional pack fields to
`CourseFile` (and copy them into `CourseMeta`) **before** any `route.json` may
carry those keys. Unknown root fields today reject the file at parse time.

Defaulting works like this:

1. **Parse:** optional pack fields on the root object; map into `CourseMeta`.
2. **Resolvers** (`records_key_for`, `badge_id_for`, `layout_seed_for`,
   catalog helpers): explicit JSON wins; otherwise user-route defaults
   (`route:{id}`, `fnv1a(id)`, `badge_id` = route id, `catalog.builtin` false).
3. **Shipped built-in loops** document `catalog`, `records_key` (`route:{id}`),
   `badge_id`, and `layout_seed` on each `godot/routes/<id>/route.json` so
   behaviour needs no Rust id tables.

**Decided (owner, greenfield):** records use `route:{id}` everywhere; no
bare-id compatibility for old saves.

---

## Ordered migration slices

One concern per slice. Slices that touch the same files run **sequentially**.
Worker class: **Coding** for Rust/JSON schema/tests/docs; **Gemini 4 Neon High**
only for visual/3D/theme art called out in [world-building.md](world-building.md).

### C1. Pack metadata on `route.json`

| | |
| --- | --- |
| **Concern** | Ship optional pack fields on the parser and `CourseMeta`, with defaulting that reproduces today’s shipped built-in loops **without** editing shipped JSON bytes. |
| **Depends on** | None |
| **Worker** | Coding |
| **Files** | `crates/pp-course/src/parse.rs` (`CourseFile`), `course.rs` (`CourseMeta`), `docs/course.md` (field table), this doc |
| **Parser gate** | Extend `CourseFile` under `deny_unknown_fields` first. Optional root fields (names as implemented): `catalog` (`builtin`, `order`), `records_key`, `badge_id`, `layout_seed`. Map into `CourseMeta`; expose resolvers `records_key_for(route_id, meta, reversed)`, `badge_id_for(route_id, meta)`, `layout_seed_for(route_id, meta)`. |
| **Status** | Implemented. Shipped built-ins document pack fields in JSON; resolvers use explicit metadata or generic defaults. **C3** switched `play.rs` / `group.rs` to those resolvers. |
| **Done when** | Shipped built-ins carry correct pack metadata; unit tests cover omitted-field defaults for user ids (`my_loop` → `route:my_loop`, `fnv1a`); explicit JSON overrides win; `CRATE=pp-course ./x test`, `./x typecheck`, and `./x lint` clean. |

### C2. Folder-scanned built-in catalog

| | |
| --- | --- |
| **Concern** | Wire Godot route scans and headless catalog loading to folder packs, without duplicate picker rows before C3. |
| **Depends on** | C1 (metadata for ordering and keys) |
| **Worker** | Coding |
| **Strategy** | **(a) Dedup:** `register_routes` must **not** append a scanned id that `default_choices()` already owns (today a hardcoded skip of the shipped built-in folders; after C3 the same rule keyed off catalog ids). **(b)** Headless catalog keeps `include_str` loaders in `default_choices()` — no Godot scan. **(c)** New built-in ids (not in `default_choices()`) register from Godot scan and **insert** by `catalog.order` in **R5b** (G-C3-catalog), not as a trailing Custom row. |
| **Headless load** | Godot play uses `routes.rs` (`DirAccess` on `res://routes/`). `Session` startup and unit tests have no Godot I/O. Until C3, the shipped `Course::*()` `include_str!` helpers (or an optional filesystem scan of `godot/routes/` when the repo path exists) remain the Godot-free source for those loops. `./x course-check --built-in` may scan `godot/routes/` while helpers stay for speed. |
| **Files** | [course-isolation-agents.md](course-isolation-agents.md): **G-C2** (`pp-course-check.rs` / `--built-in` scan only). Catalog dedup and built-in insert are **R4 / R5b** (G-C3-session, G-C3-catalog), not G-C2. |
| **Status** | Implemented. `./x course-check --built-in` scans `godot/routes/`. Catalog dedup and built-in insert landed with **C3**. |
| **Done when** | `./x course-check --built-in` scans `godot/routes/` by directory (not only the shipped helpers); shipped built-in loops each appear **once** in the catalog (no duplicate when their folders are scanned); optional `catalog.order` in pack metadata is parsed and **C3** honours it in picker sort. |

### C3. Collapse built-in `CourseChoice` variants

| | |
| --- | --- |
| **Concern** | One JSON-route choice type (reuse `Custom { id }` or add `Route { id }`) for all folder-scanned loops; keep settings serde strings unchanged. |
| **Depends on** | C2 |
| **Worker** | Coding |
| **Files** | See [course-isolation-agents.md](course-isolation-agents.md) registration waves **R3–R6** and **R5b** (G-C3-shim through G-C3-catalog, G-C3-docs, G-R-proof). |
| **Status** | Implemented. Settings `penguin_pass` still loads. JSON routes use `CourseChoice::Custom` / `json_route(id)`. |
| **Done when** | Settings `penguin_pass` still loads; picker labels/descriptions/theme/mood/bots come from parsed route; Godot theme stem always follows `course.theme()`; multiplayer clients accept host payloads; no remaining `match` on shipped built-in variants outside compatibility shims; each route id appears **once** in the Godot picker (`default_choices()` + deduped `register_routes`, per **G-C3-catalog**). |

### C4. Theme metadata W1

| | |
| --- | --- |
| **Concern** | Add optional `climate`, `ground_style`, `horizon`, `water`, `audio` to theme JSON per [world-building.md](world-building.md) §6B (W1); defaults reproduce current behaviour. |
| **Depends on** | [world-building.md](world-building.md) **X1** (`pp-theme`) and registration **R5b** ([course-isolation-agents.md](course-isolation-agents.md) **G-C4**). World track does **not** grow `pp-view/src/theme.rs`. |
| **Worker** | Coding (schema + parse); **Gemini 4 Neon High** if default JSON values need visual tuning |
| **Files** | [course-isolation-agents.md](course-isolation-agents.md) wave **W1** (G-C4): `crates/pp-theme/`, `godot/themes/{alpine,desert,farmland,jungle}.json` |
| **Status** | Implemented. Theme JSON carries W1 blocks; `pp-theme` owns parse, defaults, and validation. |
| **Done when** | Themes parse with new blocks optional; missing blocks behave as today’s `theme.name` branches. |

### C5. Remove `theme.name` branching (W2)

| | |
| --- | --- |
| **Concern** | Drive horizon, terrain shader uniforms, verge colours, trail tint, crowds, atmosphere, and ambience from `Theme` fields; load theme files without closed `include_str!` name lists. |
| **Depends on** | C4 |
| **Worker** | Coding; **Gemini 4 Neon High** for any visual regression fixes after `./x shots` |
| **Files** | See [course-isolation-agents.md](course-isolation-agents.md) world waves **W2–W5** (same work as [world-building.md](world-building.md) W2). C8 lint slice is scheduled there as **G-C8-lint**, parallel with other W2 agents. |
| **Status** | Implemented / closed. Horizon, ground, crowds, ambience, labels, and auto-landmarks read `Theme` fields; `kinds_for` removed. Gemini 4 Neon High signed off recaptured alpine, desert, and farmland visual parity after `horizon.bearing_rad`. Remaining documented fallbacks: `pp-theme` `NameDefaults` omission fills; lint `MISSING_THEME_MAX_STRAIGHT_M` (1500 m) when the theme file is missing. |
| **Done when** | No production `theme.name` branches remain for shipped themes; omission defaults either live on JSON or are acceptable documented fallbacks; **Coding** runs `./x shots`; **Gemini 4 Neon High** inspects `target/shots/verify/` for alpine, desert, and farmland and signs off on visual parity **after** any bearing or horizon field changes. |

### C6. Landmark kinds as data

| | |
| --- | --- |
| **Concern** | Declare kit ids, static props, optional procedural `ops`, offsets, clearance, and `spans_road` in `godot/kits/<id>.json`; the engine runs a shared `KitOp` interpreter, not per-landmark Rust composers. |
| **Depends on** | C5 (theme load path) |
| **Worker** | Coding; **Gemini 4 Neon High** for new mesh kits |
| **Files** | `godot/kits/*.json`, `world/landmarks/`, `crates/pp-course/src/lint.rs` (unknown pinned landmark id) |
| **Status** | Closed. `LandmarkKind` is removed. `spawn_one` loads kits only; `compose/kit_ops` executes kit `ops`. Kit metadata drives spanning, clearance, and pads. Lint resolves pinned ids against kit ids and aliases. |
| **Done when** | `./x course-check --strict` fails on unknown pinned landmark id; new landmarks ship as kit JSON (props and existing `ops`) without new per-id composer tables. |

### C7. Retire Penguin Pass terrain fallbacks

| | |
| --- | --- |
| **Concern** | Remove `penguin_pass_km0_village_landmark` and `penguin_pass_hut_landmark` once no route relies on them. |
| **Depends on** | C6 (preferred) or verification only |
| **Worker** | Coding |
| **Files** | `crates/pp-godot/src/world/terrain.rs`, call sites in bake/placement pipeline |
| **Status** | Done. Terrain fallbacks deleted; shipped `penguin_pass/route.json` pins `village` and `hut`. |
| **Done when** | Shipped `penguin_pass/route.json` still pins `village` and `hut`; ride matches current shots; fallbacks deleted. |

### C8. Lint caps from metadata

| | |
| --- | --- |
| **Concern** | Move `biome_max_straight_m` and similar theme-keyed tables onto theme JSON or route overrides. |
| **Depends on** | C4 |
| **Worker** | Coding |
| **Files** | `crates/pp-course/src/lint.rs`, theme JSON `lint.max_straight_m` |
| **Status** | Implemented. `biome_max_straight_m` reads the theme file; generic default when the pack is missing. |
| **Done when** | `straight-diversity` cap reads from theme data; alpine/desert/farmland caps unchanged numerically. |

### C9. Process gate (docs)

| | |
| --- | --- |
| **Concern** | Document and enforce: missing primitive → engine slice first; course pack waits for JSON field or kit id. |
| **Depends on** | Team agreement (no code strictly required) |
| **Worker** | Coding (docs only) |
| **Files** | [CONTRIBUTING.md](../CONTRIBUTING.md) (courses paragraph or short subsection), [AGENTS.md](../AGENTS.md) rule 9 or the Authored route JSON table row, [course-design.md](course-design.md) review gate, this doc |
| **Status** | In place. Entry points link C9. |
| **Done when** | Those three entry points link [course-isolation.md](course-isolation.md) C9; reviewers ask “does an engine slice exist?” before approving course-pack Rust edits. |

### C10. Post-isolation authoring checklist

| | |
| --- | --- |
| **Concern** | Single checklist for a new course after C1–C3 (and world slices as needed). |
| **Depends on** | C3 minimum |
| **Worker** | Coding (this doc § below) |
| **Status** | Checklist exists in [Authoring checklist (after C3)](#authoring-checklist-after-c3); linked from [course-lessons.md](course-lessons.md). |
| **Done when** | [Authoring checklist (after C3)](#authoring-checklist-after-c3) is complete and linked from [course-lessons.md](course-lessons.md). |

---

## After isolation: files a course build may touch

| Always | Sometimes |
| --- | --- |
| `godot/routes/<id>/route.json` | `courses/<id>/generate.rs`, `courses/<id>/*.rs` |
| [course.md](course.md) player summary | [course-design.md](course-design.md) only if proposing new global rules |
| [course-lessons.md](course-lessons.md) retrospective entry | `godot/themes/<stem>.json` when using a new biome stem after W1 |
| | `tools/models/`, `godot/assets/manifests/`, [assets.md](assets.md) for new meshes (Gemini 4 Neon High) |

A course build does **not** touch `course_sel.rs`, `session.rs` `register_routes`
ignore lists, `play.rs` per-id tables, or new `KitOp` handlers when it stays
inside existing theme fields, kit ids and `ops`, crossing styles, and gallery
kinds.

---

## What still belongs in game files

| Area | Examples |
| --- | --- |
| Physics & centreline | `pp-course` integration, `Ride::step`, surface `Crr` |
| Generic world | `Field::height`, chunk planner, river carve, galleries, branch roads |
| Kit `ops` interpreter | Shared `KitOp` handlers in `compose/kit_ops` (walls, pastures, docks, and similar procedural kit steps) |
| Infrastructure | `Catalog`, async bake/upload, multiplayer codec, settings shell |
| New primitives | New crossing style, gallery kind, `KitOp` variant, or theme block |

---

## Done criteria (whole migration)

Full isolation closes both gates below.

### 1. Registration gate (after C3)

After C3 a new folder already registers from the Godot scan; this gate proves
**built-in pack** behaviour (`catalog.order` placement, records key, reverse
ride, `./x course-check --built-in`, and ride-together payload), not first
appearance in the catalog.

1. Add a **dummy** built-in course folder under `godot/routes/` using only existing
   theme stems, landmark ids, crossings, and galleries, with pack metadata set on
   that file only.
2. Confirm **with zero Rust edits** for that course id: the dummy behaves as a
   built-in pack — catalog placement from metadata (`catalog.order` among shipped
   loops), `records_key` from metadata or defaults (`route:{id}` when omitted),
   forward and reverse ride, inclusion in `./x course-check --built-in`, and
   ride-together `CoursePayload` fingerprint/JSON.
3. Remove the dummy folder unless the owner asks to keep it.

### 2. World gate (after C4–C8)

After theme metadata (**C4** done), `theme.name` removal and visual signoff
(**C5** done), kit landmark data (**C6** done), Penguin fallback retirement
(**C7** done), and lint caps from metadata (**C8** done):

1. A course that stays inside existing themes and kit landmark ids (props and
   known `ops`) does **not** require a new `theme.name` branch, a new `KitOp`
   handler, or a `course.name()` fallback in engine code.
2. Unknown pinned landmark ids fail `./x course-check --strict`.
3. A **new biome** ships as a `godot/themes/<stem>.json` file plus the kit rows
   in [assets.md](assets.md); **Gemini 4 Neon High** runs `./x shots` and
   inspects `target/shots/verify/` for that theme.

Both gates must pass before the migration is complete.

---

## Authoring checklist (after C3)

Use this when adding a real built-in loop:

1. Pick structural variety per [world-building.md](world-building.md) §7 roster rule.
2. Author `godot/routes/<id>/route.json`; set `theme`, `mood`, `bots`, pins, zones.
3. Set pack metadata (C1) on **this** `route.json`: `catalog.builtin`,
   `catalog.order`, `records_key`, `badge_id`, and `layout_seed`. Every new
   built-in must set these fields explicitly. Shipped built-in `route.json`
   files already carry them; match that shape (`records_key` as `route:{id}`).
4. Run `./x course-check --strict godot/routes/<id>/route.json` and
   `./x course-shots <id>` when visuals matter.
5. Update [course.md](course.md); add a lesson to [course-lessons.md](course-lessons.md)
   if the build surfaced a new invariant.
6. Do not add Rust registration lists; verify picker and `register_routes` pick up
   the folder automatically.

---

## Open decisions for the owner

| Question | Status |
| --- | --- |
| Bare records keys for built-ins / legacy saves? | **Decided:** greenfield; shipped and user routes use `route:{id}`; no bare-id shim |
| Lonely Road arcade `badge_id` vs theme stem? | **Decided:** `badge_id` is `lonely_road`; `theme` stem remains `farmland` |
| Every-course `COURSES` set? | **Decided:** `penguin_pass`, `millbrook_crossing`, `redrock_caldera`, `lonely_road`, `flat`, `rolling`, `mountain`, `desert` |
| Require pack metadata on every built-in `route.json`? | Yes for new loops. Shipped built-ins document `catalog`, `records_key`, `badge_id`, and `layout_seed`; the C1 compatibility table is gone |
| Keep `Course::penguin_pass()` test helpers? | **Decided:** allowed as thin `include_str` loaders; the tiny `test_fixture` loop stays out of the catalog |
| Keep the dummy built-in course folder after proof? | Delete unless requested |

---

## Executing C1 (starter recipe)

A worker implementing **only C1** from this section:

1. Open `crates/pp-course/src/parse.rs` (`CourseFile`, `deny_unknown_fields`) and
   `course.rs` (`CourseMeta`). Read today’s behaviour in `play.rs` (`records_key`,
   `badge_course`, `layout_seed`) and `group.rs` (`seed_of`).
2. Add **optional** root fields to `CourseFile` so serde accepts them. Copy into
   **`CourseMeta`** (reuse that struct; do not add a parallel metadata type).
3. Implement resolvers that take **route folder id** (from the **caller** —
   `parse_course` does not know it; JSON has `name`, the folder has `id`) +
   `CourseMeta` + reversed flag: `records_key_for`, `badge_id_for`,
   `layout_seed_for`, plus catalog helpers as needed. Callers supply id from
   Godot `RouteEntry.id`, the settings course string, multiplayer offer id, or
   tests.    When a meta field is `None`, apply user-route defaults (`route:{id}`,
   `badge_id` = route id, `fnv1a(id)`). Shipped built-in JSON documents
   explicit `records_key`, `badge_id`, and `layout_seed` (Lonely Road
   `badge_id` → `lonely_road`).
4. **Do not** edit bytes of `godot/routes/penguin_pass|millbrook_crossing|
   redrock_caldera|lonely_road/route.json`. Tests use `Course::penguin_pass()`
   etc. or inline minimal JSON without the new keys.
5. Unit tests: pass an explicit `route_id` into resolvers (parse alone cannot
   supply it). Omitted fields for a generic id (`valley_loop`) get
   `route:valley_loop`, `badge_id` = id, and `fnv1a(id)`; explicit JSON wins.
   Use `pp_course::test_fixture` for a minimal loop in crate tests — not a
   catalog route.
6. Document the new fields in [course.md](course.md) (defaults column explains
   omitted-field defaults vs explicit pack metadata on shipped loops).
7. Leave `play.rs` and `group.rs` call sites on the old `match` arms; **C3**
   switches them to the resolvers.
8. Run `CRATE=pp-course ./x test`, `./x typecheck`, and `./x lint`.