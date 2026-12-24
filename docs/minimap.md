# Ride minimap

> **Status:** Coding for the ride map has landed. Geometry lives in
> `pp-view` `minimap.rs`. Draft paint and HUD wiring live in `pp-godot`
> `hud_minimap.rs`, using the **Minimap (draft)** numbers in [ui.md](ui.md).
> Settings → Minimap hides the panel. Gemini 4 Neon High has not restyled
> the widget, drawn mockups, or judged `./x shots`. Remaining work is
> listed in [Done and remaining](#done-and-remaining).

The ride HUD now has a corner plan-view map as well as the course
skyline, the next-kilometre chart, `DIST`, and `LAP` or `LEFT`. The map
answers **where on this road am I, and which way does the loop go from
here?** That matters most on a Figure-8 (Millbrook Crossing, Redrock
Caldera), where the two lobes share one skyline distance axis.

## Done and remaining

| Slice | State | Notes |
| --- | --- | --- |
| **MM0** visual design | Draft only | Grok wrote **Minimap (draft)** in [ui.md](ui.md). No SVG/PNG mockups. Gemini restyle and shot judgement still open. |
| **MM1** projection | Done | Sample, north-up fit, cache, loop close, open ends. `PathSample` re-exported from `pp-session`. |
| **MM2** rider mark | Done | Project, heading, start/finish, ridden/ahead split. |
| **MM3** Rider-centred window | Done | 800 m behind and ahead, rider-centred, uniform scale so the window fits the well. No axis stretch. Rebuild when the rider moves ~8 m. All ride kinds. |
| **MM4** paint | Draft done | `hud_minimap.rs` paints the ui.md draft. Gemini may restyle. |
| **MM5** plumbing | Done | `Hud::present` builds and updates the map from `Session::path()` and `lap_distance_m`. Cache clears on course change. |
| **MM6** settings | Done | `settings.minimap` default on. World & ride row. Off hides the map only. |
| **MM7** segment ticks | Done | Climb and sprint start ticks. Landmark diamonds were not requested by a Gemini MM0, so they are still open. |
| **Grade colouring** | Done | Ahead split paints 2.5 px `grade_color` runs on the HUD gradient scale. |
| **MM8** other riders | Done | `play().bots` dots, including ride-together neighbours folded into that list. |
| **Heading-up** | Done | Default directional (forward up, rider centred). Upper-right `D`/`N` click toggles north-up; session-only, not in settings. |
| **MM9** closeout | Partial | README, roadmap, game.md, session.md, AGENTS.md updated. `./x shots` inspect by Gemini is still open. |
| **MM1b** picker reuse | Open | Course picker still uses its own `route_map` fit. |

Still open after the coding pass:

- Gemini 4 Neon High restyle of the draft widget, mockups, coverage check, and `./x shots` judgement (MM0 / MM9 visual).
- Landmark diamonds on the map.
- Optional MM1b: share the fit helper with the course picker.
- Later ideas in [Out of scope](#9-out-of-scope-later).

Lane-accurate offset from the centerline is not planned: the player asked
for grade colouring only and declined lane offset on the ride map.

The ride map is a 2D HUD instrument in `pp-view` and `pp-godot`. It is
not a new crate.

Related specs that stay authoritative:

- [ui.md](ui.md) — HUD principles, 1280×800 frame, coverage budget, chips
- [game.md](game.md) — ride screen, cameras, `--no-hud`
- [session.md](session.md) — `path()`, `fill_ahead`, course facts
- [course.md](course.md) — centerline, reverse, coordinates
- [menu_style_guide.md](menu_style_guide.md) — settings row geometry
- [multiplayer.md](multiplayer.md) — neighbour distances and HUD cards
- [art-direction.md](art-direction.md) — travel-poster look
- [world-building.md](world-building.md) — crate owners

---

## 1. Goal

When the work is done:

1. During a ride, a compact plan-view map sits in a corner of the
   1280×800 frame and shows the rider on the road.
2. Every ride kind draws a local window around the rider (800 m behind and
   ahead along travel), with the rider centred in the well, uniform scale,
   and strokes clipped to the square. Open and Endless windows clamp at
   the travel start; loops wrap distance.
3. Reverse rides use the same world polyline, with the start mark and
   heading following travel direction.
4. The skyline and the next-kilometre chart stay. The map is plan view;
   those two stay elevation and grade.
5. Settings can hide the map. `--no-hud`, pause, and the settings overlay
   hide it with the rest of the HUD.
6. Pace riders and ride-together neighbours appear as dots once the solo
   map is readable.
7. `pp-view` owns the geometry and the tests. `pp-godot` paints. No new
   crate. No second camera. No `SubViewport` of the 3D world.

A generated route stays a byte-for-byte promise. The map samples the
loaded `PathSample`. It does not rewrite `route.json`.

---

## 2. What already exists

Reuse these. Do not invent a parallel sampler.

| Piece | Where | What the map can take |
| --- | --- | --- |
| Ride path | `Session::path()` → `PathSample` | `position_at`, `tangent_at`, `length_m`, `wraps` |
| Closed / open course | `Session::course()` | Landmarks, named segments, reverse helpers |
| Player pose | `telemetry.lap_distance_m`, `distance_m` | Marker on the lap; odometer for bots |
| Lane | `play_state.lane()` | Optional lateral offset; skip in the first paint |
| Skyline samples | `course.profile(20.0)` / `endless_profile_points` | Elevation only. The map samples **x/z** from `PathSample` |
| Picker polyline | `course_sel.rs` `route_map` / `route_map_path` | Same bbox-fit idea. Private, coarse, picker-only |
| Picker paint | `screens/route_map.rs` `RouteMap` | Normalized `(x, z)` polyline, start dot, direction tick |
| Review map | `pp-course` `render_map_svg` | Grade colour, landmarks, segments, start `S` |
| Bots | `group().bots()` `total_distance_m` | Wrap on a loop with `Course::position_at` |
| Peers | `room_peers()` | Same odometer; `align_distance` for loop copies |
| Segments | `play().segments` | Climb / sprint / lap spans for ticks |
| HUD hide | `shows_hud`, `--no-hud`, `ToggleHud` | Map follows the HUD layer |
| Settings toggles | `arcade`, `ghost` | Pattern for a `minimap` bool, default on |

The live HUD is one full-screen `ConsoleBoard` plus a stacked
`MinimapBoard` in `crates/pp-godot/src/hud/` and `hud_minimap.rs`.
`ElevationStrip` is allocated and kept hidden. [game.md](game.md) still
describes an older Margin/Column tree; trust the code.

`pp-view` already depends on `pp-session`. Map sampling can call
`Session::path()` or take `&dyn PathSample` after a thin re-export.
`pp-view` has no direct `pp-course` dependency today. Prefer
`PathSample` through the session. Add a crate edge only if a later
slice finds that smaller.

Picker `route_map` fits a short sample list into the unit square. The
ride map needs a denser sample so a Figure-8 crossing still reads, and
it must keep the polyline in memory across frames. Build that cache when
the course is installed, next to `hud.set_profile`. Do not resample a
closed lap every frame.

---

## 3. Product rules

These are behaviour rules. Pixel boxes, stroke widths, and colours
belong to the visual slice.

### 3.1 What the map shows (solo, first ship)

- The road as a plan-view polyline from world **X** (east) and **Z**
  (north). Y is unused.
- The rider as a mark on that polyline, from `lap_distance_m` (closed
  and open) or path distance (Endless).
- A heading triangle from `tangent_at` (via the transformed `MapMark` heading),
  so the rider can see which way the road leaves the mark.
- Start (and finish, on an open route).
- Ridden road versus road ahead, in the same spirit as the skyline’s
  `ridden` split. Exact colours belong to the visual slice.
- North-up. The loop shape stays put while the rider moves. Heading-up
  stays a later option: progress tracking wants a stable picture of the
  course.

### 3.2 Later overlays

Climb and sprint ticks, pace-rider dots, ride-together neighbour dots,
and grade-coloured road ahead on the HUD gradient scale now paint on the
draft map. Still waiting:

- Landmark diamonds.

Lane-accurate offset from the centerline was declined for the ride map.

### 3.3 Course kinds

| Ride | Polyline | Marker distance |
| --- | --- | --- |
| Closed loop | Local window along the lap; distances sample unwrapped, wrap only at `position_at` | `lap_distance_m`, wraps |
| Open route | Local window; clamp at start and finish | `lap_distance_m`, clamped |
| Reverse | Same world points; travel order and start follow `Course` reverse helpers | Travel distance |
| Endless Road | Same local window; rebuild when the rider moves ~8 m from the build centre | Path distance; `course_facts().length_m` is 0 |

Endless cannot reverse and cannot enter ride-together. The map still
draws.

A 100 km generated route still fits in the well. The rider mark stays
large enough to see at 640×400 (the existing half-size HUD check).

### 3.4 HUD contract

[ui.md](ui.md) principles still bind:

1. The ride is the picture. HUD coverage stays near the current budget
   (console + skyline already sit near 20 % of the frame). The visual
   slice measures coverage with the map on and writes the result into
   [ui.md](ui.md).
2. One glance, one answer. The map answers “where on the course”. Power
   stays the hero number.
3. Readable from the saddle. The rider mark and the loop silhouette
   stay legible on the existing 640×400 half-size HUD check.
4. Colour never carries meaning alone. Ahead / behind, start, and other
   riders also use shape or a label if a label is needed.
5. Safe margin 32 px. Content stays inside x 32–1248, y 32–768.

Occupied zones the map must not cover without a written layout in
[ui.md](ui.md):

| Zone | Occupants |
| --- | --- |
| Top-left, y 32 down | Trainer chip, pad badge, draft chip, workout card |
| Top-centre, y 32 | Climb / sprint panel; toasts |
| Top-right, y 32 down | Menu chip. With the map on, the group-ride card sits below the map. With the map off, the ghost chip and group-ride card stack here. |
| Mid-left / mid-right, y 562 | Power, lane, brake hints; fish; powerup slot |
| Bottom, y 614–768 | Skyline and console. Chase camera keeps wheels above y 614 |

The panel sits at x 1104, y 80, 144 × 144, under the menu chip. The
riders card sits below the map. Gemini may move it after a mockup
collision check.

Cast to TV already streams the HUD, so a painted map appears on the TV
with no extra Cast work.

The companion dashboard keeps its elevation profile. A dashboard map is
out of scope until the ride map ships.

### 3.5 Boundaries

- The map is a 2D polyline on the HUD. A `SubViewport` of the 3D world
  would cost Mobile-renderer time and fight the load contract in
  [game.md](game.md).
- Elevation and plan view stay separate instruments. The skyline stays.
- The first ship is a read-only instrument. Pan, zoom, and click wait.
  The menu chip stays the HUD click target unless the visual slice
  writes a different rule into [ui.md](ui.md).
- `./x course-check` maps stay the course-review picture.

---

## 4. Architecture

```text
Session::path() / telemetry / bots / peers
        │
        ▼
pp-view  minimap.rs     sample, bbox-fit, markers, window
        │                 unit tests, no Godot
        ▼
pp-godot hud paint      design-frame pixels from ui.md
        │
        ▼
Hud CanvasLayer         hidden with the rest of the HUD
```

### 4.1 Model (`pp-view`)

New module `crates/pp-view/src/minimap.rs`. It owns:

- Sampling a `PathSample` into world `(x, z)` points.
- Fitting those points into a design-frame rectangle with equal scale
  on X and Z (same idea as `route_map`, shared helper so the picker can
  reuse it later).
- Projecting a distance-along-path to a pixel on that fit.
- Heading in map space from `tangent_at`.
- Endless window rebuild.
- Reverse travel distance.
- Optional later: segment ticks, bot/peer marks.

`pp-godot` receives pixel polylines and marks. It does not call
`position_at`.

Cache the static polyline on course install. Each frame, update the
rider mark (and later other riders). Endless rebuilds the window when
the rider nears the window edge.

Screen Y: world +Z is north. The picker currently stores normalized
`(nx, nz)` and draws `nz` as screen Y, so north sits toward the bottom
of that well. The ride map builds **north-up** geometry in `pp-view`, then
by default **orients heading-up** so travel points to the top of the well
and the rider's right stays on the right, matching the chase camera.
Click the upper-right `D`/`N` letter to switch to north-up (`N`) or back to
directional (`D`). That toggle is session-only; there is no settings row for
orientation. Gemini may restyle the letter in [ui.md](ui.md).

### 4.2 Paint (`pp-godot`)

Each painted HUD surface lives in its own file under `hud/`, with the
map in `hud_minimap.rs`. Map drawing sits on a full-viewport
`MinimapBoard` stacked above `ConsoleBoard`, so a map update only
`queue_redraw`s that board. Do not grow `hud/mod.rs` with another full
surface if a sibling module can own the strokes.

Draw order: decide in the visual slice. A sensible default is after
the skyline and before or after chips, as long as the map never covers
the hero power or the climb panel.

`Hud::present` refreshes telemetry and calls `sync_minimap`. The cache
keeps the fitted route; `sync_minimap` rebuilds draw data only when the
window recentres, orientation or visibility changes, or the rider mark
moves about one design pixel or heading about one degree. Course change
in `note_course` clears the cache; the next present rebuilds from
`Session::path()`.

### 4.3 Settings

Add `minimap` to `Settings`, default true, same load/save path as
`ghost`. Comment in the settings header. Menu: **World & ride**, next
to Ghost, existing 48 px row. `pp-view` `menu/` state first, then
`pp-godot` paints the row. Missing key loads as on.

`settings.minimap`, the Settings **Minimap** row, and persistence match
`ghost`. Off hides the map and leaves the skyline.

Pause and settings already hide the whole HUD. The map does not need
its own hide path.

### 4.4 Frame loop

`Session::tick` stays non-blocking. Map sampling is a handful of
`position_at` calls on the main thread at course install, then a few
projections per frame. No worker. No Godot node on a worker.

---

## 5. Slice guide

One concern per slice. Slices that write the same file run in order.
Visual slices use `gemini-4-neon-high`. Mechanical Rust, JSON, tests,
and docs wiring use a coding agent. A coding agent may run `./x shots`.
Only Gemini inspects the PNGs.

Paint used the Grok **Minimap (draft)** numbers in [ui.md](ui.md).
Gemini restyle still owns mockups and shot judgement.

### Slice map

| Id | Concern | Owner | Writes | Blocked by |
| --- | --- | --- | --- | --- |
| **MM0** | Look: corner, size, stroke, marks, mockups, coverage, north-up note | Gemini 4 Neon High | [ui.md](ui.md), `docs/img/ui/src/` mockups, this file’s visual notes | — |
| **MM1** | Path sample, bbox fit, cache polyline, reverse, loop close | Coding | `pp-view` `minimap.rs`, `lib.rs`, tests | — |
| **MM2** | Rider mark, heading, start/finish, ridden/ahead split | Coding | `minimap.rs` tests | MM1 |
| **MM3** | Endless sliding window | Coding | `minimap.rs` tests | MM1 |
| **MM4** | Paint the solo map from MM0 numbers | Coding | new HUD paint module, `hud/` draw call | MM0, MM2 |
| **MM5** | Install cache, present each frame, hide with HUD | Coding | `game/course.rs`, `game/node.rs`, `game/present.rs`, HUD setters | MM4 |
| **MM6** | Settings toggle and menu row | Coding | `settings.rs`, `pp-view` `menu/`, Godot menu paint, [session.md](session.md), [ui.md](ui.md) menu list | MM5 |
| **MM7** | Segment ticks (and landmark diamonds if MM0 asked) | Coding | `minimap.rs`, paint module | MM5 |
| **MM8** | Pace riders and ride-together dots | Coding | `minimap.rs`, present/adapters, [multiplayer.md](multiplayer.md) | MM5 |
| **MM9** | Shot inspect, docs closeout, README line | Gemini inspect + coding docs | `./x shots`, [game.md](game.md), [roadmap.md](roadmap.md), [README.md](../README.md) | MM6 (MM7/MM8 if they landed) |

MM7 and MM8 are independent of each other after MM5. They both touch
the paint module, so run them one after the other.

Picker reuse of the MM1 fit helper is optional follow-up **MM1b**. It
touches `course_sel.rs` and `screens/`. Do not block the ride map on
it.

### Waves

| Wave | Slices | Why together / apart |
| --- | --- | --- |
| 0 | MM0 and MM1 | Visual design and Godot-free geometry share no files |
| 1 | MM2, then MM3 | Both write `minimap.rs` |
| 2 | MM4 | Needs MM0 numbers and MM2 marks |
| 3 | MM5 | Needs paint |
| 4 | MM6 | Needs a visible map to toggle |
| 5 | MM7, then MM8 | Shared paint module |
| 6 | MM9 | Full picture, then docs |

Stop a wave if the previous gate failed. Do not paint from guessed
coordinates.

### Gates

| After | Gate |
| --- | --- |
| MM0 | Mockup PNG exists. [ui.md](ui.md) has a Ride HUD minimap subsection with frame numbers. Coverage with the map on is written down. Collision with chips, hints, console, and the climb panel is resolved in the mockup. |
| MM1 | `CRATE=pp-view ./x test` covers fit, loop close, reverse travel, and a Figure-8 sample whose two lobes stay distinct. |
| MM2 | Tests: marker at 0 sits on start; marker at mid-lap sits on the polyline; heading follows reverse. |
| MM3 | Tests: Endless window contains the rider; rebuild threshold; no assumed lap length. |
| MM4–MM5 | `./x typecheck`, `./x lint`, `CRATE=pp-godot` / view tests as touched, `./x smoke`. Map visible on a closed ride with `--no-bluetooth --fake-trainer`. Hidden under pause and `--no-hud`. |
| MM6 | Toggle persists. Off hides the map and leaves the skyline. |
| MM7–MM8 | Unit tests for tick/dot projection. Smoke still passes. |
| MM9 | Gemini inspects `target/shots/verify/` (and a Figure-8 ride if the verify set has one). README and roadmap match the shipped behaviour. |

Every coding slice: `./x typecheck`, `./x lint`, and the tests for the
crate it touched. After a load-path change: `./x smoke`. After paint:
`./x shots`.

---

## 6. Worker briefs

Paste one brief per worker. Fill in MM0 numbers before MM4.

### MM0 — visual design (Gemini 4 Neon High)

```text
Design the ride minimap for Penguin Pass. Visual work only.

Read docs/minimap.md, docs/ui.md (Ride HUD, principles, coverage),
docs/art-direction.md. Inspect current HUD mockups under docs/img/ui/.

Deliver:
- Corner, size, padding, stroke, rider mark, start mark, heading tick,
  north tick, ridden vs ahead treatment, panel surface.
- How the map sits with trainer/menu chips, climb panel, hints, skyline,
  console, workout card, and group-ride card.
- North-up convention and whether a north tick is drawn.
- Coverage percent with the map on, same method as ui.md Coverage.
- Half-size 640x400 check: loop silhouette and rider mark still read.
- Mockup SVG/PNG for at least: closed loop, Figure-8, Endless window,
  map hidden.
- ui.md subsection under Ride HUD with the numbers.

Do not edit Rust. Do not invent a second palette.
Return: files changed, chosen corner, coverage, open questions.
```

### MM1 — projection model

```text
Add crates/pp-view/src/minimap.rs. Sample PathSample into world (x, z),
fit into a rectangle with equal X/Z scale, cache the polyline.

Closed loop: close the ring. Open route: leave ends open.
Reverse: travel helpers, same world points.
Do not paint. Do not edit `hud/`. Do not change route JSON.

Unit tests in that module. CRATE=pp-view ./x test.
Return: files changed, public types, test names.
```

### MM2 — rider mark

```text
Extend pp-view minimap.rs: project lap_distance_m to a pixel, heading
from tangent_at, start/finish marks, ridden vs ahead split of the
polyline. Tests only plus the model. No Godot paint.
```

### MM3 — Endless window

```text
Extend pp-view minimap.rs for Endless Road: sliding (x, z) window around
the rider, rebuild when the rider nears the edge, no lap length.
Reuse PathSample. Tests. No Godot paint.
```

### MM4 — paint

```text
Paint the solo minimap using only numbers and tokens already written in
docs/ui.md by MM0. New pp-godot module for the strokes; call it from
ConsoleBoard::draw. Mechanical wiring. Do not restyle. Do not inspect
shot PNGs. ./x typecheck, ./x lint, ./x shots (run only).
```

### MM5 — ride plumbing

```text
On course install, build the MM1 cache beside hud.set_profile (closed,
open, endless). Each present, update the rider mark from telemetry.
Hide with the HUD (pause, --no-hud, ToggleHud). No settings row yet.
```

### MM6 — settings

```text
settings.minimap default true. Menu row in World & ride beside Ghost,
existing 48 px row. Off hides the map only. Update session.md and the
settings comments. Tests for load default and round-trip.
```

### MM7 — segment ticks

```text
Project play().segments climb/sprint spans onto the cached polyline.
Reverse and wrap. Paint only as ui.md specifies. Tests in pp-view.
```

### MM8 — other riders

```text
Project bots and room_peers onto the map with the same wrap rules as
the 3D bots. Solo map stays unchanged when the lists are empty.
Update docs/multiplayer.md with one paragraph. Tests.
```

### MM9 — closeout

```text
Coding: README live-numbers sentence, roadmap checkbox, game.md HUD
contents, session.md map data contract, AGENTS.md file list if
minimap.rs / paint module landed.

Gemini: inspect ./x shots verify PNGs and any Figure-8 / Endless frames.
Judge readability, collisions, coverage. Do not rewrite layout in this
slice unless the inspect fails; if it fails, return the miss to MM0/MM4.
```

---

## 7. Tests the model must keep

Write these in `pp-view` (and settings tests in `pp-session`):

- Fit keeps aspect: a long thin route does not stretch to fill both
  axes.
- Closed sample list ends where it starts.
- Open sample list does not invent a closing chord.
- Reverse start mark sits at the travel start when that differs from
  the stored JSON start.
- Rider at `lap_distance_m` lands on the projected polyline within a
  small pixel tolerance.
- Figure-8: two points with the same skyline distance neighbourhood
  but different `(x, z)` stay apart on the map.
- Endless window contains the rider mark after a rebuild.
- Missing or tiny path yields no panic and no draw (empty polyline).
- `minimap = false` loads; missing key is true.

Godot smoke stays `--no-bluetooth --fake-trainer`. No test opens BlueZ
or the public network.

---

## 8. Docs to touch when the behaviour lands

Each behaviour slice updates its doc in the same change:

| Slice | Doc |
| --- | --- |
| MM0 | [ui.md](ui.md) Ride HUD |
| MM5 | [game.md](game.md) ride screen contents; [session.md](session.md) interface calls |
| MM6 | [session.md](session.md) settings; [ui.md](ui.md) if the menu lists ride toggles |
| MM8 | [multiplayer.md](multiplayer.md) HUD |
| MM9 | [README.md](../README.md), [roadmap.md](roadmap.md), [AGENTS.md](../AGENTS.md) |

This plan stays the slice guide until Gemini finishes the visual
closeout in MM9.

---

## 9. Out of scope (later)

- Pinch zoom, pan, click-to-course
- Dashboard or Cast-only map layout
- Terrain, water, or landmark meshes on the map
- Replacing the course-picker `RouteMap` (MM1b may share the fit math)
- Editing courses from the map
- A new crate

---

## 10. Next action

1. Gemini 4 Neon High restyles the draft map, writes mockups, and
   judges `./x shots` (remaining MM0 / MM9 visual).
2. Coding may then add landmark diamonds if the restyle asks for them.
3. MM1b (picker fit reuse) stays optional.
