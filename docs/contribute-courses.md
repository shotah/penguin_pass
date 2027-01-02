# Contribute a course

Thanks for bringing a ride to Penguin Pass. A **course** here is the world the
rider pedals through: horizontal path, stored 3D centreline, crossings, rivers,
zones, pinned landmarks, and the theme plus kits that dress the corridor. The
game has one authored Godot scene ([`godot/main.tscn`](../godot/main.tscn)); Rust
and Godot build the rest at runtime from `route.json`, theme JSON, kits, and
meshes.

You can work alone, pair with Cursor, ChatGPT, Claude, Gemini, Grok, or any
coding assistant you like. The human still runs the review commands, reads the
SVG reports, and looks at the pictures before calling a loop done.

Two doors:

1. **Ride it yourself** — drop a custom `route.json` under `user://routes/` and
   restart the game.
2. **Propose a built-in loop** — add `courses/<id>/generate.rs` (optional helpers),
   check in `godot/routes/<id>/route.json`, update [course.md](course.md), and open
   a PR after the review gate in [course-design.md](course-design.md).

Deeper specs live in [course.md](course.md), [course-design.md](course-design.md),
[course-lessons.md](course-lessons.md), and [course-isolation.md](course-isolation.md).

## What a course file owns

`route.json` is the pack. It carries identity, geometry, engineering, and
scenery. Full field tables and defaults are in [course.md](course.md) (*Modular
and custom routes*) and [course-isolation.md](course-isolation.md) (*What
`route.json` already owns*).

| Area | Examples |
| --- | --- |
| Identity and copy | `name`, `description`, `closed`, `kind` (`road` or `trail`) |
| World selectors | `theme`, `mood`, `bots`, `arcade`, `horizon_bearing_rad`, `water_table_y`, `road_wear`, `trough` ([trough.md](trough.md)) |
| Horizontal path | `start`, `segments` (lines and arcs; angles positive to the right) |
| Elevation | `centerline` as `[x, y, z]` metres; ride grade is **derived** from those points |
| Engineering | `crossings` ([bridges.md](bridges.md)), `surfaces`, `rivers`, `galleries`, `cliffs`, `branch_roads` |
| Pacing and scenery | `zones`, `landmarks`, `signs`, `named_segments` |
| Built-in pack metadata | `catalog`, `records_key`, `badge_id`, `layout_seed` |

Coordinates are metres, right-handed, **Y up**. Heading zero points toward +X
and a positive turn goes toward +Z, to the rider's right. The bike mesh faces
−Z in Godot; course travel direction comes from the centreline tangent, not
Godot’s forward axis. See [coordinates.md](coordinates.md) before trusting a
top-down map, and [world-pipeline.md](world-pipeline.md) for what each field
changes in the world.

When `centerline` is present, **do not store `grade`** on the same file. Bake or
refresh the centreline with:

```bash
./x route-centerline --write godot/routes/<id>/route.json
```

See [course-height.md](course-height.md) for how ride elevation and grade are
computed from the stored points.

## Pick a theme and existing kits

Theme files use stems such as `alpine`, `desert`, `farmland`, and `jungle` under
[`godot/themes/`](../godot/themes/):

| Stem | Typical use |
| --- | --- |
| `alpine` | Default when `theme` is omitted on a route (for example shipped Penguin Pass) |
| `desert` | Redrock-style arid circuits |
| `farmland` | Open prairie and highway mood |
| `jungle` | Tropical karst and river valley ([jungle-kit.md](courses/jungle-kit.md)); Welcome to the Jungle (`welcome_to_the_jungle`) is the built-in loop |

Set `"theme": "<stem>"` on the route root. Choose `mood` (`energetic`, `cruising`,
`solitary`) and `bots` (`true` or `false`) for music and pacing bots.

**Landmarks** pin kit ids. Each `landmarks[].id` must match a kit id or alias in
[`godot/kits/`](../godot/kits/) (for example `village`, `hut`, `abandoned_barn`,
`lookout_tower`). List the kit JSON filenames you plan to pin and paste that list
into your AI brief so pins stay valid under `./x course-check --strict`.

A **new crossing style, gallery kind, `KitOp`, or theme block** needs an engine
slice first (C1–C8 or world work). Reviewers use [course-isolation.md](course-isolation.md)
**C9** before approving course-pack Rust that only needed JSON. See the isolation
doc’s *Target boundary* table.

### Roadside signs (`signs`)

Optional `"signs": [ ... ]` on `route.json` pins **blank biome signboards** with
course-authored copy (see [signs.md](signs.md)). Omit the array on routes that
do not need boards; generated v1 presets stay unchanged when `signs` is absent.

Each entry is one board on the stored forward centreline:

| Field | Role |
| --- | --- |
| `distance_m` | Metres along the forward centreline |
| `side` | `"left"` or `"right"` shoulder |
| `style` | Material slug (below) or omit to inherit the route theme default |
| `title` | Primary line (required) |
| `subtitle` | Optional second line |
| `back_title` | Opposite face for reverse rides |
| `target_distance_m` | Live countdown toward this forward distance (wayfinders) |
| `road_m` | Lateral offset from centreline (default ≈ 4.5 m; keep ≥ 3.6 m on roads) |
| `one_way` | When `true`, hide on reversed laps |

**Style slugs:** `wood`, `bamboo`, `rock`, `coast`, `wayfinder`. Alpine ships
`wood` as the theme default; other biomes set their own default in
`godot/themes/<stem>.json` when you add one.

Placement: keep signs ≥ 15 m from bridge `crossings`, ≥ 25 m apart on the same
`side`, and clear of landmark road corridors (`./x course-check` reports
`sign-crossing`, `sign-crowding`, and `sign-road-clearance`).

Example (welcome board + summit wayfinder):

```json
"signs": [
  {
    "distance_m": 32.0,
    "side": "right",
    "style": "wood",
    "title": "Welcome to Pingouin",
    "subtitle": "Elev. 420 m",
    "back_title": "Leaving Pingouin",
    "road_m": 4.6
  },
  {
    "distance_m": 278.0,
    "side": "right",
    "style": "wayfinder",
    "title": "Col du Pingouin",
    "target_distance_m": 8420.0,
    "one_way": true
  }
]
```

Built-in generators can build the array in Rust (for example
`courses/penguin_pass/signs.rs`) and serialize it beside `landmarks`.

## Design rules (contributor language)

The binding spec is [course-design.md](course-design.md). These ideas matter most
when briefing an assistant:

- **Design in 200 W ride-time**, not raw distance. The default rider profile in
  the design guide ties grade to minutes per kilometre.
- **Mix left and right turns** and vary straight lengths; ease tight arcs with
  compound entry and exit curves.
- **Compression then release**: enclosed corridors, then openings (viaducts,
  balconies, meadows, saddles).
- **Hero landmarks** in the forward cone minutes before arrival; pace visual beats
  about **45–90 s** apart at simulated 200 W.
- **Roster identity**: a new built-in should differ from shipped loops on at least
  two structural axes (planform, elevation signature, act order).
- **Roadside furniture**: default zones to `"furniture": "none"`; keep walls and
  fences brief and single-sided.
- **Rivers** are world-length watercourses: downhill only, no stub that starts
  and ends beside a bridge while still visible from the road. A `crossing` spans
  water; it does not replace a full channel. See [course.md](course.md),
  [course-lessons.md](course-lessons.md) (§1 and §23), and [course-design.md](course-design.md).

Seeded **pp-routegen v1** output is a byte-for-byte promise; do not change
existing v1 generator fingerprints ([route-generator.md](route-generator.md),
[course-isolation.md](course-isolation.md)).

## Pairing with an AI assistant

### What you decide before prompting

Spend a few minutes on paper (or in the chat title) so the assistant does not
reuse another loop by accident:

- Biome and theme stem (`alpine`, `desert`, `farmland`, `jungle`, or another
  existing stem after an engine slice).
- Closed loop versus open road (`closed`: `true` or `false`).
- `kind`: paved `road` or gravel/dirt `trail`.
- Mood and whether pacing bots ride (`bots`).
- A one-paragraph **ride story** (what the rider feels act by act).
- How this loop differs from **shipped** loops on planform, elevation, and act
  order ([course-design.md](course-design.md) *Distinct Roster Identity*).

### Setup

Follow [CONTRIBUTING.md](../CONTRIBUTING.md):

```bash
git clone https://github.com/shotah/penguin_pass.git
cd penguin_pass
./x fetch
./x toolbox    # once, for Podman-based Cargo
```

Day to day, `./x build` and `./x play` wrap Cargo in the toolbox image. On a
machine with a host linker (CI-style), `PP_NATIVE=1` runs Cargo directly.

### What to paste into the assistant

Attach or paste, in one message if possible:

1. [AGENTS.md](../AGENTS.md) (rules 8–12 and the course table rows).
2. This file.
3. [course.md](course.md), [course-design.md](course-design.md),
   [course-lessons.md](course-lessons.md), and the [Authoring checklist (after C3)](course-isolation.md#authoring-checklist-after-c3) in [course-isolation.md](course-isolation.md).
4. One existing pair: `courses/<id>/generate.rs` and matching
   `godot/routes/<id>/route.json` close to your target biome.
5. The list of **kit ids** you will pin (stems of `godot/kits/*.json` you intend
   to use).
6. The **theme** stem JSON (`godot/themes/<stem>.json`).

Ask the model to work in **small slices** and stop after each slice for your
review.

| Slice | Output |
| --- | --- |
| 1. Story and silhouette | One-paragraph pitch, act list, top-down sketch in words (turn mix, footprint idea) |
| 2. Horizontal segments | `start`, `segments`, closure check for loops |
| 3. Elevation / centreline | `centerline` `[x,y,z]`, no stored `grade`; run `./x route-centerline --write` when baking |
| 4. Zones and furniture | `zones` with restraint defaults |
| 5. Landmarks and named segments | Pins only to known kit ids; `named_segments` for climbs and sprints |
| 6. Rivers, crossings, galleries | World-length hydrology; bridge decks on mild grade |
| 7. Pack metadata | For built-ins: `catalog`, `records_key`, `badge_id`, `layout_seed` |
| 8. Docs | Row in [course.md](course.md); lesson in [course-lessons.md](course-lessons.md) if you learned something new |

### Human checks after each slice

1. Parse: invalid JSON or a non-closing loop fails at load time ([course.md](course.md)).
2. Linter and review sheet:

   ```bash
   ./x course-check --report-dir target/course-review godot/routes/<id>/route.json
   ```

   Open `<slug>-map.svg` and `<slug>-profile.svg` in `target/course-review/`.
   Target **zero errors**; justify or fix warnings ([course-design.md](course-design.md)).

3. Tour and targeted shots:

   ```bash
   ./x course-shots <id>
   ```

   Inspect `target/shots/course-tour/<slug>/`. For rivers and bridges, also
   capture helicopter frames left and right of every crossing ([course-lessons.md](course-lessons.md) §6).

4. Ride it: `./x play --` with your usual flags; use `--fake-trainer` when you
   have no hardware ([CONTRIBUTING.md](../CONTRIBUTING.md)).

### How to prompt for fixes

Paste **one invariant at a time**:

- The exact linter line or `./x course-check --json` finding.
- A cropped metric from `<slug>-metrics.json` or the profile SVG (dead stretch,
  turn balance, max straight).
- A PNG and what looks wrong in the saddle (floating prop, pinched leg, stub river).

Ask for a minimal diff to `generate.rs` / `route.json`, then re-run
`./x course-check` and rebuild if the route is a built-in (`include_str!`).

### In-repo agents versus outside contributors

Maintainers who use Cursor agents inside this repo follow [AGENTS.md](../AGENTS.md)
and [`.cursor/rules/visual-work-models.mdc`](../.cursor/rules/visual-work-models.mdc):
**`grok-5-beta-high`** authors or judges all in-repo visual work, including
course-layout sightlines, world and rider 3D, humans, crowds, and inspecting
`./x course-shots` and `./x shots`.

**Outside contributors may use any assistant.** A PR is still reviewed against
[course-design.md](course-design.md), [course-lessons.md](course-lessons.md), and
[art-direction.md](art-direction.md). Maintainers apply the same visual discipline
when judging screenshots.

Mechanical JSON edits, generator arithmetic, and linter fixes can stay on a
general coding model; sightline, landmark staging, and “does this read from the
saddle?” judgements should involve a human who studied the shot PNGs.

### What AI often gets wrong here

| Pitfall | Do instead |
| --- | --- |
| Single-sign ovals or symmetric rectangles | Mix L/R turns; vary straight lengths ([course-design.md](course-design.md)) |
| Parallel switchback combs | At most a few varied hairpins, then a traverse or balcony |
| Abrupt straight-to-tight-arc snaps | Compound easements on tight bends |
| Storing `grade` beside `centerline` | Centreline only; `./x route-centerline --write` |
| Short river stubs beside bridges | World-length downhill channels ([course.md](course.md)) |
| Continuous `stone-wall` / `wood-fence` on open road | Brief single-sided accents; default `furniture: "none"` |
| Props or fences in the road corridor | Clearance rules in [art-direction.md](art-direction.md) |
| Editing `crates/pp-course` for data-only course | Stay in `courses/` and `godot/routes/` unless C9 engine slice exists |
| Changing pp-routegen v1 fingerprints | New seeds or blueprint API only ([route-generator.md](route-generator.md)) |
| Editing only checked-in `route.json` for a built-in | Change `courses/<id>/generate.rs`, regenerate JSON |

### Sample starter prompts

**Story and silhouette**

```text
You are helping author a new Penguin Pass built-in loop. Read the pasted course-design.md and course.md.
Theme stem: farmland. Kits I will pin: abandoned_barn, abandoned_farmstead, windmill, pasture.
Target: a solitary 200 W highway loop unlike lonely_road on planform (more coastal arc, fewer right-angle legs).
Output only: ride story (one paragraph), act list with approximate 200 W minutes, and design targets for turn balance and max straight.
Do not write JSON yet.
```

**Horizontal path slice**

```text
Using the agreed story, add start + segments for id `prairie_coast` in courses/prairie_coast/generate.rs (new file).
Match patterns from courses/lonely_road/generate.rs for closure and JSON export.
Closed loop, kind road, theme farmland, mood solitary, bots false.
Output the Rust diff only. No centreline yet.
```

**Fix one linter warning**

```text
./x course-check reported turn-balance warning: minority turn share 18%.
Here is the map SVG excerpt and metrics JSON: [paste]
Change only the horizontal segments between 4000 m and 7000 m to add one right-hand sweeping curve without shrinking plan clearance below 25 m.
```

## Ride a custom route locally

Custom layouts ([course.md](course.md)):

- `user://routes/<id>/route.json`
- `user://routes/<id>.json`

The route **id** is a lowercase slug: `[a-z][a-z0-9_-]*`.

On Linux with `./x play`, Godot maps `user://` to:

`~/.local/share/godot/app_userdata/Penguin Pass/routes/`

Example:

```bash
mkdir -p ~/.local/share/godot/app_userdata/Penguin\ Pass/routes/my_valley/
cp my_valley/route.json ~/.local/share/godot/app_userdata/Penguin\ Pass/routes/my_valley/route.json
./x play
```

Flatpak installs use a separate data root ([flatpak.md](flatpak.md)):

`~/.var/app/io.github.shotah.PenguinPass/data/godot/app_userdata/Penguin Pass/`

Place custom routes under `routes/` in that folder (same `user://routes/<id>/`
layout).

A user route that **omits** catalog fields appends after the default catalog in
the picker and uses records key `route:{id}` ([course.md](course.md)).

## Propose a built-in loop (PR path)

### Registration

A new folder `godot/routes/<id>/route.json` with a **new** id is picked up by
the Godot scan. Set pack metadata so the row inserts among shipped loops. **Do
not** add a `CourseChoice` enum arm or a `register_routes` ignore id
([course-isolation.md](course-isolation.md)).

Shipped pack metadata shape (example from `lonely_road`):

```json
"catalog": { "builtin": true, "order": 13 },
"records_key": "route:lonely_road",
"badge_id": "lonely_road",
"layout_seed": 2,
"theme": "farmland"
```

Every new built-in must set `catalog.builtin`, `catalog.order`, `records_key`
(as `route:{id}` unless documented otherwise), `badge_id`, and `layout_seed`
explicitly ([course-isolation.md](course-isolation.md#authoring-checklist-after-c3)).
For a new loop, pick an unused `catalog.order` after reading the shipped packs
in `godot/routes/`; do not copy `13` from the example unless that slot is free.
Set `records_key` to `route:{id}` for your new id.

### Generator and regeneration

Handcrafted built-ins live under [`courses/<id>/`](../courses/). Cargo bins are
declared in [`courses/Cargo.toml`](../courses/Cargo.toml) as `generate_<id>`.

Regenerate JSON after editing `generate.rs`. Replace `generate_lonely_road` with
the matching bin from [`courses/Cargo.toml`](../courses/Cargo.toml) for the
course you are authoring. The bin writes `godot/routes/<id>/route.json`.

Default workflow (Podman toolbox, same invocation `./x` uses via `run_cargo` in
[`x`](../x)):

```bash
./x toolbox   # once
podman run --rm \
  -v "$PWD:/src" \
  -v penguin-pass-cargo:/usr/local/cargo/registry \
  -v penguin-pass-git:/usr/local/cargo/git \
  -w /src \
  -e CARGO_HOME=/usr/local/cargo \
  penguin-pass-toolbox \
  cargo run -p pp-courses --bin generate_lonely_road
```

On a host that can link Rust (CI-style), use the same bin with
`PP_NATIVE=1`:

```bash
PP_NATIVE=1 cargo run -p pp-courses --bin generate_<id>
```

Furniture and zone changes for shipped loops should start in the **generator**,
then regenerate JSON, not only hand-edit the checked-in file
([course-design.md](course-design.md)).

Rebuild the GDExtension after regenerating a built-in route, because shipped
JSON is `include_str!` into the library:

```bash
./x build
```

### Built-in PR checklist

From [course-isolation.md](course-isolation.md#authoring-checklist-after-c3):

1. Confirm roster identity per [course-design.md](course-design.md) *Distinct Roster Identity*.
2. Author `godot/routes/<id>/route.json`; set `theme`, `mood`, `bots`, zones, pins.
3. Set C1 pack metadata on that file.
4. Run `./x course-check --strict godot/routes/<id>/route.json` and
   `./x course-shots <id>` when visuals matter.
5. Update [course.md](course.md); add a lesson to [course-lessons.md](course-lessons.md)
   when the build surfaced a new invariant.
6. Confirm the picker picks up the folder without new Rust registration lists.

Before opening the PR, run [CONTRIBUTING.md](../CONTRIBUTING.md) checks:

```bash
./x typecheck
./x lint
./x test
./x smoke
```

## Review commands

| Step | Command |
| --- | --- |
| Linter | `./x course-check <route.json>` — zero errors; justify warnings |
| Review sheet | `./x course-check --report-dir <dir> <route.json>` — map SVG, profile SVG, metrics, stops |
| All built-ins | `./x course-check --built-in` (optional `--report-dir`) |
| Strict flagship bar | `./x course-check --strict <route.json>` — zero warnings for new flagship routes |
| Centreline bake | `./x route-centerline --write <route.json>` |
| Course tour PNGs | `./x course-shots <id>` or path to JSON |
| General visuals | `./x shots` — `target/shots/verify/` |

Flagship routes aim for a clean `--strict` pass ([course-design.md](course-design.md)
*Mandatory review gate*).

## Further reading

- [course.md](course.md) — schema and physics
- [course-design.md](course-design.md) — design rules and review gate
- [course-lessons.md](course-lessons.md) — retrospective pitfalls
- [course-isolation.md](course-isolation.md) — what stays out of engine crates
- [course-height.md](course-height.md) — centreline height ownership
- [world.md](world.md) — themes, kits, terrain stack
- [jungle-kit.md](courses/jungle-kit.md) — jungle theme status
- [art-direction.md](art-direction.md) — corridor clearance and silhouettes
- [CONTRIBUTING.md](../CONTRIBUTING.md) — setup and PR hygiene