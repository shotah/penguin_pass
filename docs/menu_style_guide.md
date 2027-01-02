# Menu style guide

Binding layout and information architecture for every menu, overlay,
picker, stats screen, and confirm dialog. Numbers are pixels in the
1280×800 design frame unless a section says otherwise.

[ui.md](ui.md) owns colour, type, the HUD, and the component sheet.
This guide owns which container a screen uses, what order the rows
are in, what is allowed to take focus, and how a menu change is
reviewed. A menu change that disagrees with this file is wrong even
when it matches an older screenshot.

## Scope and relationship to `docs/ui.md`

| Document | Owns |
| --- | --- |
| [ui.md](ui.md) | Colour tokens (`ink` `#0B1220`, `night` `#12203F`, `slate` `#39425A`, `snow` `#F4F8FF`, `mist` `#B4C0D4`, `dusk` `#7C8AA3`, `sun` `#FFD166`, `good` `#3DD68C`, `warn` `#FFB23E`, `bad` `#FF5A52`, the seven-step effort ramp). Barlow Semi Condensed (18–88 px at 800p). Tabular numerals (`tnum`) on every changing number. HUD anatomy, row states, button and switch geometry, hint glyphs, hold-to-repeat, wrap-around. |
| This guide | Menu layout geometry, information architecture, ordering, focus, scrolling, shared formatting, and the visual review gate. |

Reuse the [ui.md](ui.md) layout constants. Do not invent a second
palette or a second type scale.

- Safe margin 32 px. Content stays inside x 32–1248 and y 32–768
  (1216×736). Scrims may fill the window.
- Every menu panel except the title page shows a 40 px `×` close control
  in its upper right, inset 8 px. A click is Back. Settings keeps the
  control clear of the dashboard QR.
- Grid 4 px. Radii: row 10, menu panel 16, dialog 20.
- Row heights: 48 (settings and list row, pitch 50), 64 (device row
  and title item), 56 (button).
- Screen title 36 px Bold `snow`. Standard and wide panels open at
  y 92, under a title whose baseline is y 68.
- Focused row: `sun` fill, `ink` text. Contrast of `ink` on `sun` is
  13.0. Pressed is `#E9BC52` for 80 ms.
- Dialog shadow: a second flat panel, black at 35 %, 8 px down.
  Menu panels have no shadow.
- Scale is `min(width / 1280, height / 800)`. At 1920×1080 that is
  1.35. The same five tiers are laid out in the 1280×800 frame and
  scaled. Do not design a separate 1080p menu.

Input (D-pad, A, B, Menu, keyboard twins, 400 ms then 10 Hz repeat)
stays in [ui.md](ui.md) Navigation. This guide adds the back stack
and which row is focused when a screen opens.

## Layout tiers

Five containers. Every screen below uses one of them.

Today `screens/` draws 480 px cards in the top left, and `menu.rs`
anchors the settings panel to the full rect (a 1208×744 box inside
the frame). Both are retired. A two-row subpage does not get a
1208×744 panel. A stats screen does not get a 480 px column.

| Tier | Screens | x | y | Width | Height | Surface | Radius |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Title rail | Title | 72 | badge y 80; first item y 284 | 400 | content | none | item 14 |
| Standard menu | Pause, Settings, Trainers, Heart rate, Cast to TV, Ride Together hub, address, lobby | 220 | 92 | 840 | 624, up to 660 | `Surface::Menu` | 16 |
| Rider & bike | Rider & bike | 40 | 92 | 460 | content, bottom ≤ 768 | `Surface::Menu` | 16 |
| Wide data | Course picker, Workout picker, Metrics, Trends, Progress, Summary | centred | 92, or 48 when the title sits inside the panel | 960–1160 | 660–700, bottom ≤ 768 | `Surface::Menu` | 16 |
| Confirm | Quit, End ride, Restart ride | 360 | 16 px above centre | 560 | fits content | `Surface::Dialog` | 20 |

`Surface::Menu` is `ink` at 94 %, 1 px `snow` at 12 %, radius 16.
`Surface::Dialog` is `ink` at 98 %, the same border, radius 20, plus
the dialog shadow. Both come from `pp-godot/src/ui_style.rs`.

Centring: x = `(1280 − width) / 2`. An 840 px panel is x 220. A 960 px
panel is x 160. A 560 px dialog is x 360. A 1160 px panel is x 60,
still inside the 32 px margin (right edge x 1220). Rider & bike stays
at x 40 (right edge x 500) so the right half of the frame stays clear.

### 1. Title rail

Transparent rows over the title gradients from [ui.md](ui.md): left
scrim `ink` 86 % at x 0, 50 % at x 432, 0 % at x 720; foot scrim
`ink` 0 % at y 640 to 70 % at y 800. No `Surface::Menu` card behind
the list.

| Part | Geometry |
| --- | --- |
| Items | x 72, width 400, height 64, pitch 68, first at y 284. Label at x 100, 32 px |
| Rider | Stays right of x 500. The rail never covers the rider |

Badge, wordmark, course card, and version keep the coordinates in
[ui.md](ui.md) Title.

### 2. Standard menu

The [ui.md](ui.md) menu panel: x 220, y 92, 840×624. Rows inset 12
(x 232, width 816). This is the panel for Pause, Settings, and every
hardware or ride-together subpage. When the companion dashboard is
running, Settings also shows a square QR of the dashboard URL in the
top-right of the page, on a snow card with 16 px rounded corners, 24 px
from the panel and from the screen edge.

Height is 624 (bottom y 716). A list that needs one more section may
grow to 660 (bottom y 752). It does not grow past 660, and it does
not jump to 1208×744 because a subpage has two rows. The explanation
line and the hint bar pin to the panel bottom. They do not stay at a
hardcoded y 653 when the panel is 660 tall. The hint bar stays clear
of row text. Panel bottom stays ≥ 32 px above y 800.

### 3. Rider & bike

Left-side `Surface::Menu` panel: x 40, y 92, width 460, radius 16.
Rows inset 12 (x 52, width 436). Height follows the list. Bottom
stays ≤ 768, and the panel stops at x 500 so the rider stays clear
of it, as on the title rail.

The window scrim is light or zero, so the live 3D rider and bike stay
in full view on the right half while the rider cycles options.

**Rider & bike** owns cosmetics: `Rider`, `Kit`, `Bike`, and, from
R1–R4 in [rider-direction.md](rider-direction.md), `Helmet` and the
`Bot riders` cast toggle (`Classic` / `All`). **Settings → Rider and
zones** owns physics and physiology: `Rider weight`, `Bike weight`,
`FTP`, and the heart-rate zones. Watts, `RiderProfile` weight, CdA,
Crr, the FIT file, Strava, and multiplayer fairness stay on that
settings group. An unlocked frame or species does not change them.

### 4. Wide data screen

One centred panel, 960 to 1160 px wide, inside the 1216 px safe area.
Max height 660 when the screen title sits above the panel (y 92,
bottom 752). Max height 700 when the title sits inside a panel that
starts at y 48 (bottom 748). Bottom never passes y 768.

Summary keeps the [ui.md](ui.md) card: x 160, y 92, 960×580, content
inset 40. That is the narrow end of this tier.

| Screen | Inside the panel |
| --- | --- |
| Course picker, Workout picker | Two panes. List on the left, fixed preview on the right. Recommended split in a 1160 panel with 24 px inset and a 24 px gutter: list 440, preview 648. Course and workout row height is fixed. Map, profile, facts, and workout text stay in the preview pane. On the catalog list, **Direction** is pinned above that scroll. |
| Metrics | Two columns of stats under section headers. The list is the full inner width, not a 480 px column. |
| Trends | Chart across the inner width, then a two-column trend summary and a recent-rides list. The chart's height is reserved first so the list cannot cover it. |
| Progress | Two-column badge grid, or one list at the full inner width. Not a 480 px left column. |
| Summary | The 960×580 card. Headline row, secondary row, actions. Content stays inside the card. |

Course picker content (map well, profile, seed cells, facts) keeps
the sizes in [ui.md](ui.md) Course picker, placed inside the right
pane rather than at absolute x 64 / x 544 on the window.

### 5. Confirm dialog

Width 560, centred (x 360), 16 px above centre. Height is
`200 + 30 × body lines`, from [ui.md](ui.md). Title 32 px Bold at
x + 32, baseline y + 60. Body 20 px `mist` from y + 100, pitch 30.
Two buttons 240×56, 16 px apart, 32 px from the bottom and the
sides. `Surface::Dialog`, radius 20, drop shadow. Never a
1208×744 box.

The safe button is on the left and takes focus. See Ordering.

## Information architecture and ordering

### Primary first, destructive last

The first row is the thing the rider opened the screen to do. The
last row is the exit. `Quit`, `Restart ride`, `End ride`, and
`Leave group` are last. They are never in the middle of a list.

Title order follows the rule above: primary action first (`Start ride`),
ride setup next (**Course**, **Workout**, **Cast to TV**, **Trainer**,
**Heart rate**), then the **Rider** accordion, **Ride together**, the
**Stats** accordion, **Settings**, and `Quit` last. Groups start
collapsed. Each parent shows an 18 px `▶` when collapsed and `▼` when
expanded.
Children indent under the parent. **Rider** holds **Rider & bike**.
**Stats** holds **Progress**, **Metrics**, and **Trends**.
`Trainer` and `Heart rate` are top-level title rows so pairing is visible
on the first screen. The live Title, Pause, and Settings rows are the
`pp-view` enums and tests. Title tests look rows up by label.

Pause opens on `Resume`. Contextual ride actions sit under it. `End ride`
is last. `Restart ride` sits immediately above `End ride` (solo only),
not among preference rows.

### Settings is preferences and devices

Settings holds preferences and device configuration only. It does
not hold session lifecycle actions. `Quit`, `Restart ride`, and
`End ride` live on Title, Pause, and the confirm dialog.

Settings uses accordion sections: Hardware, Rider & zones, Ride,
Display, Audio, Announcer, and Connections. At most one group is
expanded. Collapsed groups keep the header and hide their rows.
Settings headers are focusable for D-pad, keyboard, and hover.
Down and Up move across headers and the open section's rows; they
never expand a collapsed section. Accept on a collapsed header
opens that group and keeps focus on the header; Accept on an
expanded header collapses it. Right on a collapsed header opens
that group and keeps focus on the header; Right on an expanded
header leaves it open. Moving focus off the open group
collapses it. Opening Settings focuses Trainer and expands
Hardware. Back from Trainer pairing, Heart rate, or Cast to TV
returns to that row, so that section is expanded. Hover on a
header focuses it without expanding. A click on a header expands
or collapses like Accept. Headers show `▶` collapsed and `▼`
expanded. Open-section rows indent under the header. Rider &
zones is weight, FTP, and heart-rate zones.
`Rider`, `Kit`, and `Bike` belong to the `Rider & bike` screen.

### Group long lists

A fully open list of focusable rows stops at about 12–15. Past that,
add tabs or non-focusable section headers. Metrics and Trends need
sections. Settings needs accordion sections: one expanded group,
collapsed groups keep the header. A fully open Settings list with
x count rows and every group expanded fails this rule.

### Contextual visibility

A row that cannot do anything is omitted. It is not shown disabled
and inert.

| Row | Shown when |
| --- | --- |
| Workout intensity, skip interval | Pause, and only while a structured workout is running |
| Riders, Leave group | The rider is in a group |
| Invite | The rider is in a group and Steam is active |
| Steam hub rows (`Host a ride`, `Friends riding`, `Find a ride`, `Ride now`) | `caps.steam` |
| `Host on this network` | `caps.direct` and not `caps.steam` |
| `Join an address` | `caps.direct` |

Ride Together visibility already lives in
`pp-view/src/together/`. New multiplayer rows follow that table.
Disabled rows that [ui.md](ui.md) already specifies (trainer
resistance and difficulty with no trainer) stay disabled, because
they explain a preference that will apply once a trainer connects.
A control that is a no-op for the whole visit is hidden instead.

### One home and a real back stack

Every subpage remembers the screen and the row that opened it.
Back returns there.

| Path | Back lands on |
| --- | --- |
| Title → Trainer | Title, `Trainer` focused |
| Title → Heart rate | Title, `Heart rate` focused |
| Title → Rider → Rider & bike | Title, Rider expanded, `Rider & bike` focused |
| Title → Cast to TV | Title, `Cast to TV` focused |
| Title → Stats → Progress / Metrics / Trends | Title, Stats expanded, that child focused |
| Settings → Trainer | Settings, `Trainer` focused |
| Title → Settings → Heart rate | Settings, `Heart rate` focused. A further Back returns to Title on `Settings` |

Back does not reset to Settings row 0, and it does not send a
Title-opened hardware page to Settings.

`Trainer`, `Heart rate`, and `Cast to TV` each have a Settings row
that opens the page. Back from those pages returns to that row, so
the accordion expands the section that holds it. On the title,
**Trainer**, **Heart rate**, and **Cast to TV** are top-level rows, as in
[ui.md](ui.md). Back uses the screen that opened the page; a title-opened
**Rider & bike** lands with **Rider** expanded; title-opened **Trainer**,
**Heart rate**, or **Cast to TV** lands on that row with no accordion
expanded unless the row is a group child.

### Safe-first confirms

The first button is the safe choice and it is focused. The second
button names the destructive act. Labels are verbs. `Yes` and `No`
are not used. B and the safe button do the same thing.

| Dialog | Focused, left | Right |
| --- | --- | --- |
| End a ride in progress | Keep riding | End ride |
| Restart | Keep riding | Restart |
| Quit from the title | Keep playing | Quit |
| Any other confirm | Cancel | The verb (`Quit`, `End ride`, `Restart`) |

## Row anatomy, contrast, and formatting

One row pattern. Left label, right-aligned value. Do not mix a
`Label: Value` string with a split `Label` / `Value` row in the
same list.

| Kind | Left | Right |
| --- | --- | --- |
| Action | Label | nothing |
| Nav | Label | Current state, then a 16 px chevron. State word (`Connected` in `good`, 20 px) sits 12 px left of the value |
| Stepper | Label | Fixed slot, `◀ value ▶`. [ui.md](ui.md): 112 px slot, 14 px arrows, always drawn. Pointer clicks on an arrow step the value; clicks on the centred value keep Accept. At a bound that arrow is `dusk` at 25 % |
| Toggle | Label | The word `On` or `Off`, then the 56×30 switch. On: `good` track, knob right. Off: `slate` track, knob left. Focus colours are the [ui.md](ui.md) switch rules |

Extra detail (dashboard address, device kind) is `mist`, in the
value column, not a second sentence glued onto the label with a
colon.

### Section headers are not focusable

`TOTALS`, `PHYSIOLOGY`, `TREND SUMMARY`, `ROUTES`, `RECORDS`, and
any other section title is a divider. Caption style from
[ui.md](ui.md): 18 px SemiBold, upper case, tracking 0.06 em,
`mist`. Up and down skip it. It has no `sun` fill. A header is not
a row index that gameplay or a test can land on.

Settings accordion headers are the exception: they are focusable,
use the normal focused-row `sun` fill when highlighted, and follow
the Settings accordion rules in [ui.md](ui.md).

### Focus contrast

Focused rows use `sun` (`#FFD166`) with `ink` (`#0B1220`) text.
`ramp-4` is the same hex as `sun`. A zone-4 bar, an amber status
dot, or a `sun` signal bar painted on a focused row disappears.

Any coloured graphic inside a row (workout zone sparkline, signal
bars, status dot) does one of these:

- Sit on a dark pill (`ink` or `night`) that stays dark when the
  row focuses, or
- Swap to an `ink`-readable palette while the row is focused.

Yellow and amber marks are not drawn naked on `sun`.

### Shared formatting

Durations, distances, power, and dates used on a menu come from
`pp-view/src/format.rs`. Screens do not format the same quantity
two ways.

| Value | Function | Shape |
| --- | --- | --- |
| Total time, ride time, lifetime time | `format_elapsed` | `h:mm:ss`, hour always present, minutes and seconds zero-padded. `51:47:00`. A minute dump such as `3107:00` is wrong on Progress, Metrics, Trends, and Summary alike |
| Lap clock, ride-together result under an hour | `format_clock` | `m:ss`, as [ui.md](ui.md) already specifies. From an hour up, results use `h:mm:ss` |
| Distance | `format_distance_km` | `2.10 km`, `100.0 km` |
| Power | `format_power_w` | `215 W` |
| Elevation | `format_elevation_m` | `134 m` |

The other rows of the [ui.md](ui.md) number table (speed, grade,
heart rate, weight, FTP) use the matching `format_*` function.
A date shown on Metrics, Trends, or Progress gets one function in
`format.rs`. Inline `format!` in `shell/rows.rs` or in Godot is not a
second formatter.

Missing values are an em dash in `dusk`, from the same module.

## Scrolling, sizing, and overflow

### Reset scroll on open

Opening a screen whose focus is row 0 sets `scroll_vertical = 0`
before the first paint. Row 0 is at the top of the viewport. A
preserved scroll offset from the last visit must not leave row 0
above the clip.

Returning to a screen restores that screen's scroll and its row
together. Restoring the row without the scroll, or the reverse, is
a bug.

### Scrollbars

A list that can grow past its height budget shows a scrollbar.
`SHOW_NEVER` is not set on that container. Leave a 16 px gutter
between the right-aligned value and the bar. 12 px is the minimum.
The value must not slide under the bar when the bar appears.

### Pools match the view

Focus never moves onto a row that was not painted. These paint
pools are fixed and drop the rest:

| Pool | Where | Cap |
| --- | --- | --- |
| Shell rows | `screens/` `ROW_POOL` | 32 |
| Summary figures | `screens/` figure labels | 14 |
| Progress badges | `screens/` badge blocks | 24 |

Settings paints the accordion: every section header, plus the rows
of the expanded section. Godot sizes the pool from the fully
expanded maximum. If the view grows and the pool does not, that is
the same bug.

Grow the pool with the view, or page in sections the rider can
actually scroll to. Do not clip silently and still let Down land
on the missing row.

### Charts

`TrendChart` computes bar tops from the container height it was
given. Reserve padding above the tallest bar so the value labels
clear the dashed FTP line and the EF sparkline. A label that
intersects either of those is a failed layout. Do not hardcode bar
coordinates for one window size and reuse them in a shorter panel.

### Focus does not reflow the list

An inline preview that grows when its row focuses pushes every row
below it and fights the scroll offset. Course map, course
description, and workout detail stay in the fixed right pane or in
a fixed footer. Selecting a row changes the pane. It does not
change the list pitch.

## Ownership and review gate

`pp-view` decides rows, order, copy, visibility, and navigation.
`pp-godot` paints the view. A new string, a new row, or a new
visibility rule lands in `pp-view` with a unit test. The Godot
file only reads the view.

| Decision | Module |
| --- | --- |
| Title, Pause, Summary, Course, Rider & bike, Metrics, Trends, Progress rows | `pp-view/src/shell/rows.rs`, `pp-view/src/shell/machine.rs` |
| Settings, pairing, Cast to TV rows | `pp-view/src/menu/` |
| Ride Together rows | `pp-view/src/together/` |
| Numbers and dates | `pp-view/src/format.rs` |
| Paint | `pp-godot/src/screens/`, `pp-godot/src/menu.rs` |

Tests and gameplay address a row by its enum (`MainRow::Quit`,
the shell row, a together row) or by a helper that looks that enum
or the visible label up. Title tests must not hardcode title
indices. A test that presses Down a fixed count to reach Quit
breaks the moment the list is grouped. Do not hardcode menu
indices.

For a layout change, show the user an early shot before polishing. Before a
menu change is done:

| Step | Command | Look at |
| --- | --- | --- |
| Menu shots | `./godot/tests/menu_shot.sh` | Every affected PNG in `target/shots/menus/`, including ride-together **Friends riding**, **Find a ride**, in-group pause (**Riders**, **Leave group**, no **Restart ride**), and **`Screen::NetRiders`** (via `debug_install_shot_lobby` and `debug_prepare_group_ride`, no Steam or sockets) |
| Typecheck | `./x typecheck` | Clean |
| Lint | `./x lint` | Clean |
| Tests | `./x test` | Clean. Narrow with `CRATE=pp-view ./x test` while iterating, then the full suite |
| Load | `./x smoke` | `PENGUIN_PASS_SMOKE_OK` |

The shot review checks the tier (width, x, radius), that Quit is
last, that the safe confirm button is focused, that row 0 is on
screen, that a long list shows a scrollbar with gutter, and that a
focused row with a zone graphic still shows that graphic.
