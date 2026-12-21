# Menu cleanup todo

Audited 3 Dec 2026 from the menu state machines and from the menu
captures `./godot/tests/menu_shot.sh` writes at 1280×800 (x count frames after
Phases 1–3).

**Status (Dec 2026):** The proposed menu architecture shipped in Phases
1–3—title and pause order, grouped settings, **Rider & bike**, layout fixes,
and the navigation stack. Treat this document as a **residual backlog** plus
historical audit (inventory tables and pre-ship bug notes below). It is no
longer a gate before reorder work.

Target ruleset: [`docs/menu_style_guide.md`](menu_style_guide.md).

**Still open (summary):** optional **Rider stats** hub instead of x count title
rows; solo-script gaps for **Friends**, **Find**, and in-ride **Riders**
(`Screen::NetRiders`) captures; **Outrun Light-Cycle** on **Rider & bike**
([`rider-direction.md`](rider-direction.md) R4 remainder); re-run **`./x smoke`**
when you care about load budgets (the old 25 km debug ready-time blocker is
obsolete—Penguin Pass is 16.5 km).

The reproducible inventory is
[`godot/tests/menu_shot.sh`](../godot/tests/menu_shot.sh), which runs
[`godot/tests/menu_shot.gd`](../godot/tests/menu_shot.gd) with
`--fake-trainer` and `--no-bluetooth`. The script prints one
`MENU_SHOT` line per frame and writes x count PNGs to `target/shots/menus/`.
Viewport is 1280×800 (`menu_shot.gd` lines 10–11 and 29). The shot
script never opens Steam, so Friends, Find, the in-ride rider list,
and the settings quit confirm are code-only.

Row text is decided in `pp-view`. Godot only paints it.

| Screen family | Text | Paint |
| --- | --- | --- |
| Title, pause, course, workout, progress, metrics, trends, summary, shell confirms | [`crates/pp-view/src/shell.rs`](../crates/pp-view/src/shell.rs) | [`crates/pp-godot/src/screens.rs`](../crates/pp-godot/src/screens.rs) |
| Settings and its subpages | [`crates/pp-view/src/menu.rs`](../crates/pp-view/src/menu.rs) | [`crates/pp-godot/src/menu.rs`](../crates/pp-godot/src/menu.rs) |
| Ride together | [`crates/pp-view/src/together.rs`](../crates/pp-view/src/together.rs) | `screens.rs` `show_together` |
| Quit-from-menu shortcut, pause Invite | [`crates/pp-godot/src/game.rs`](../crates/pp-godot/src/game.rs) | — |

## Baseline snapshot inventory

Each row is one file under `target/shots/menus/`. The script steps are
in `menu_shot.gd` `_commands` (lines 60–158).

| PNG | Screen | What the capture shows |
| --- | --- | --- |
| `01-title-top.png` | `Screen::Title`, focus row 0 | Top-left card (`screens.rs` card at 24,24, lines 91–92). Focus on `Start ride`. Order begins Start ride, Ride together, Course, Trainer, Heart rate, Settings, Workout. |
| `02-title-bottom.png` | `Screen::Title`, 10× Down | Focus on `Trends` (`TitleRow` index 10). `Quit` is row 7, above Progress, Metrics, and Trends. |
| `03-course-top.png` | `Screen::Course`, focus row 0 | `Penguin Pass` focused. The selected row expands an inline map (`RouteMap` 168×102, `screens.rs` 1173–1174). List is a top-left card, not a centered picker. |
| `04-course-bottom.png` | `Screen::Course`, 12× Down | Hidden scrollbar (`SHOW_NEVER`, `screens.rs` 733–734) clips `Endless Road` and `Penguin Pass`. List height jumps when the map preview opens and when `Direction` appears or disappears. |
| `05-workout-top.png` | `Screen::Workout`, focus row 0 | `Free ride` focused. Wide top-left card. Zone bars sit in the row. Footer says Accept starts the ride; Accept only returns to the title. |
| `06-workout-bottom.png` | `Screen::Workout`, 10× Down | Focus near `VO2` / `Pyramid`. Yellow `SUN` bars on the yellow focus fill (`Over-unders`). Scrollbar hidden, so the tail (about x count workouts) is clipped and the row under `Pyramid` is cut in half. Bars are 38 px inside a 32 px slot. |
| `07-progress.png` | `Screen::Progress` | Hardcoded 480 px column. About x count badges visible, scrollbar hidden. No focus panel. Totals clock prints `3107:00`. Badge sentences stay on one line. |
| `08-metrics-top.png` | `Screen::Metrics`, focus row 0 | 480 px column. Focus is the `TOTALS` header. Right-aligned values sit against the scrollbar. `Heart zones` detail `LTHR (z1/z2/z3/z4)` is clipped. |
| `09-metrics-bottom.png` | `Screen::Metrics`, 20× Down | Lower metrics rows. Same 480 px column and the same value/scrollbar collision. |
| `10-trends.png` | `Screen::Trends` | Chart is 480×156. A watt label such as `236` sits on the `FTP 250` dashed line and the EF sparkline. Focus starts on `TREND SUMMARY`. The first Recent ride row is sliced at the bottom of the list. Ride details are truncated twice. |
| `11-together-hub.png` | `Page::Hub` | Solo/no-Steam hub: `Host on this network`, `Join an address`, plus the Steam-down detail. Friends and Find are absent. |
| `12-together-address.png` | `Page::Address` | One row, default `127.0.0.1`, caret from `TogetherView.cursor`. |
| `13-together-lobby.png` | `Page::Lobby` | Host lobby after Accept on the hub: roster, Jersey, Course, Mode, Visibility, Bots, Fish, Powerups, Trainers only, Start, Leave group. No Invite row without Steam. |
| `14-settings-top.png` | Settings `Page::Main`, focus row 0 | Focus text is `Trainer`, and that row is scrolled above the viewport. The first visible rows are later settings lines. |
| `15-settings-mid.png` | Settings, 15× Down | Focus `Music folder` (index 15). `Restart ride` (16) and `Quit` (17) sit in the middle of the flat list. |
| `16-settings-bottom.png` | Settings, 14× more Down | Focus `Cast to TV: Off` (index 29). Colon, while every other value uses four spaces. |
| `17-pairing.png` | `Page::Pairing` | Title `Trainers`. Device rows plus `Disconnect and use the simulated rider`. Full-screen settings panel. |
| `18-heart-rate.png` | `Page::Heart` | Title `Heart rate`. One action row (`Forget this strap`) in the 1208×744 panel. Large empty area. |
| `19-cast-tv.png` | `Page::Cast` | Title `Cast to TV`. `Cast quality` and `Scan for TVs` in the same full-screen panel. Large empty area. |
| `20-confirm-quit-title.png` | `Screen::ConfirmQuit` | Narrow card. `Keep playing` then `Quit`. Safe action is first. |
| `21-pause-top.png` | `Screen::Pause`, focus row 0 | `Resume`, `Trainer` with an empty detail, `Heart rate`, `Settings`, then `End ride` above `Progress`. |
| `22-pause-bottom.png` | `Screen::Pause`, 8× Down | Free-ride pause still shows `Intensity −5%`, `Intensity +5%`, and `Skip interval`. |
| `23-confirm-end.png` | `Screen::ConfirmEnd` | Narrow card. `Keep riding` then `End ride`. Safe action is first. |
| `24-confirm-restart.png` | Settings `Page::ConfirmRestart` | Full-screen panel. `Yes` then `No`. Destructive action is first, and the panel is mostly empty. |
| `25-summary.png` | `Screen::Summary` | Summary action rows, then the figure block drawn under the row scroller. The short fake-trainer ride still builds a card that is not clipped to 800 px. A ride with segments or a workout adds figures past the 14-label pool and those lines are dropped. |

### States the solo script does not capture

Audited in code. They need a Steam or multiplayer shot before the
visual pass can call them done.

| State | Where | Why the script misses it |
| --- | --- | --- |
| `together::Page::Friends` | `together.rs` 78, rows 863–873 | Hub adds `Friends riding` only when `caps.steam` (`together.rs` 1475–1478). |
| `together::Page::Find` | `together.rs` 80, rows 876–886 | Same Steam gate. Empty copy is `No open rides.` |
| `Screen::NetRiders` | `shell.rs` 42, view 646–655 | Pause adds `Riders` only when `net.in_group` (`shell.rs` 1218–1223). |
| Settings `Page::ConfirmQuit` | `menu.rs` 202, view 395–398 | The script accepts Restart (16× Down), never Quit (index 17). Title quit is the other confirm, `Screen::ConfirmQuit`. |

## Current menu inventory and row order

Indices below are from the pre-ship audit; use `pp-view` enums and tests for live order.

### Title — `Screen::Title`

x count rows. `TitleRow::ALL` is `shell.rs` 1161–1173. Labels are
`title_rows` at 1176–1192. Focus does not wrap on a key repeat
(`move_focus`, 1971–1989).

| Index | Label | Detail |
| --- | --- | --- |
| 0 | Start ride | empty |
| 1 | Ride together | empty |
| 2 | Course | active course name |
| 3 | Trainer | trainer status (`Not paired`, `Searching`, or the trainer name) |
| 4 | Heart rate | strap status |
| 5 | Settings | empty |
| 6 | Workout | `Free ride` or the active workout name |
| 7 | Quit | empty |
| 8 | Progress | empty |
| 9 | Metrics | empty |
| 10 | Trends | empty |

Accept (`title_command`, 785–838): Start ride begins the ride. Ride
together opens the hub. Course, Workout, Progress, Metrics, and Trends
push that screen. Trainer opens Settings on the pairing page and scans.
Heart rate opens Settings on the heart page. Settings opens the main
page. Quit opens `Screen::ConfirmQuit` with focus on `Keep playing`.

### Pause — `Screen::Pause`

`pause_row_kinds` (`shell.rs` 1211–1232) always appends the three
workout rows. Group rows are inserted before `End ride`. A solo pause
is x count rows. A group without Steam invites is x count rows. A Steam group is x count rows.

| Order | Label | When | Detail |
| --- | --- | --- | --- |
| 1 | Resume | always | empty |
| 2 | Trainer | always | empty (`pause_rows` 1244) |
| 3 | Heart rate | always | strap status |
| 4 | Settings | always | empty |
| 5 | Riders | `net.in_group` | empty |
| 6 | Invite | group and `net.steam_invites` | empty |
| 7 | Leave group | `net.in_group` | empty |
| 8 | End ride | always | empty |
| 9 | Progress | always | empty |
| 10 | Intensity −5% | always, including a free ride | empty |
| 11 | Intensity +5% | always | empty |
| 12 | Skip interval | always | empty |

Footer (`pause_detail`, 1259–1264): `The ride keeps going underneath.`
In a group: `The ride keeps going. Other riders do not pause.`

`Screen::NetRiders` is a separate screen, title `Riders`, rows from
`pause_roster_rows`. Back sets `pause_index = 0` (`shell.rs` 918–920),
so focus returns to Resume.

### Settings — `Page::Main`

x count rows. `MainRow::ALL` is `menu.rs` 81–112.
`MAIN_ROW_COUNT` is x count. Painted strings are `main_view` 696–748.
There is no Heart-rate strap row. Resting, max, and threshold HR are
number steppers only.

| Index | Line | Notes |
| --- | --- | --- |
| 0 | `Trainer    {status}` | Accept opens `Page::Pairing` and scans |
| 1 | `Resistance follows the road    On/Off` | toggle |
| 2 | `Trainer difficulty    {n}%` | step 5% |
| 3 | `Rider weight    {n.n} kg` | step 0.5 kg |
| 4 | `Bike weight    {n.n} kg` | step 0.5 kg |
| 5 | `FTP    {n} W` | step 5 W |
| 6 | `Rider    ◀ {name} ▶` | arrows |
| 7 | `Kit    ◀ {name} ▶` | arrows |
| 8 | `Zwift controllers    On/Off` | toggle, plus a note |
| 9 | `Companion dashboard    {value}` | toggle |
| 10 | `Full screen    On/Off` | toggle |
| 11 | `Music volume    {n}%` | step. Hardcoded index test, `menu.rs` 1578–1581 |
| 12 | `Ambient sound    {n}%` | step |
| 13 | `Sound effects    {n}%` | step |
| 14 | `Rider breathing    On/Off` | toggle |
| 15 | `Music folder    {folder or Built-in tracks}` | Accept picks a folder |
| 16 | `Restart ride` | Accept opens `Page::ConfirmRestart` |
| 17 | `Quit` | Accept opens `Page::ConfirmQuit` |
| 18 | `Open rides folder` | |
| 19 | `Fish and powerups    On/Off` | |
| 20 | `Ghost    On/Off` | |
| 21 | `Time of day    ◀ {preset} ▶` | arrows |
| 22 | `Weather    ◀ {preset} ▶` | arrows |
| 23 | `Other riders    ◀ {count} ▶` | arrows |
| 24 | Strava connect line from `extras::strava_line` | |
| 25 | `Strava auto-upload    On/Off` | |
| 26 | `Resting HR    Auto` or `{n} bpm` | |
| 27 | `Max HR    …` | |
| 28 | `Threshold HR    …` | |
| 29 | `Cast to TV: Off` (or connecting / casting / error) | colon. `cast_main_line`, `menu.rs` 1077–1088 |

`◀ ▶` is only on Rider, Kit, Time of day, Weather, and Other riders
(`main_view` 709–738). The other steppers change with Left and Right
and do not show arrows.

### Settings subpages

| Page | Title | Rows | Back |
| --- | --- | --- | --- |
| `Pairing` | Trainers | Ranked devices (name, signal word, `saved`, `FTMS`, `Power`, `FE-C`, `power only, no resistance`, `connecting` / `connected`), then `Disconnect and use the simulated rider` (`pairing_view` 792–864) | `Page::Main`, index 0 (`pairing_command` 498–501) |
| `Heart` | Heart rate | One line per strap (`{name}  saved` when remembered), then `Forget this strap` (`heart_view` 633–652) | `Page::Main`, index 0 (`heart_command` 526–528) |
| `Cast` | Cast to TV | `Cast quality: {label}`, then `Scan for TVs` or `Stop casting`, then one row per discovered TV (`cast_view` 583–630) | `Page::Main` on `CastTv` (index 29) and `Action::CloseCast` (`cast_command` 547–549) |
| `ConfirmRestart` | Restart the ride? | `Yes`, `No`. Detail: `Distance and time go back to zero.` (`view` 390–393, `confirm_view` 1301–1309) | `Page::Main`, index 0 (`confirm` 660–662). Accept on `Yes` (index 0) returns `Action::Restart` |
| `ConfirmQuit` | Quit Penguin Pass? | `Yes`, `No`. Detail: `The ride stops. Settings are already saved.` (`view` 395–398) | same Back. Accept on `Yes` returns `Action::Quit` |

Opened from the title, Trainer and Heart rate still land in this
settings stack. The first Back does not return to the title. It opens
the flat main list at row 0.

### Course — `Screen::Course`

Built-in catalog is `default_choices` in
[`crates/pp-session/src/course_sel.rs`](../crates/pp-session/src/course_sel.rs)
lines 635–686. x count courses. User routes with the same id replace a
built-in; extra folders append. Facts come from `course_card_facts`
(`shell.rs` 321–334).

| Index | Label |
| --- | --- |
| 0 | Penguin Pass |
| 1 | Rolling 5 km |
| 2 | Rolling 10 km |
| 3 | Rolling gravel 10 km |
| 4 | Mountain 10 km |
| 5 | Desert 10 km |
| 6 | Desert gravel 10 km |
| 7 | Flat 10 km |
| 8 | Rolling 20 km |
| 9 | Desert 20 km |
| 10 | Endless Road |
| 11 | Lonely Road |
| 12 | Direction — `Forward` or `Reverse` | only while the focused row is not endless (`course_picker_shows_direction`, `shell.rs` 337–341) |

On Endless Road the Direction row is removed and the count drops by
one. Left/Right on a rerollable or endless row builds a new route.
Accept starts the focused course. On Direction, Left/Right/Accept flip
forward and reverse.

The selected row also expands a map, meta, and description
(`paint_course_overviews`, `screens.rs` 1059–1077). That changes the
list height.

### Workout — `Screen::Workout`

Built by `plan_workout_rows` (`shell.rs` 1269–1332). Title in the view
is `Workout`. Footer (`shell.rs` 768): `Free ride, or a plan. Accept
starts it from the title.`

Accept does not start the ride. It applies the choice and returns to
the title at `title_index = 0` (`workout_command` 1043–1056).

| Block | Rows |
| --- | --- |
| Free ride | `Free ride` |
| Plans | `Plan · Base Builder`, `Plan · Alpine Climber`, `Plan · FTP Booster`, `Plan · Sprint & Punch` (`pp-workout` `builtin_plans`) |
| Leave | `Leave training plan` — only while a plan is active |
| Built-ins, in `pp-workout` `builtin::workouts` order | Easy spin, Endurance, Sweet spot, Threshold, Over-unders, VO2, Pyramid, 30/30s, Sprints, Ramp test, Over-unders 3x9, VO2max 4x4, Micro-bursts, Climb pyramid, Endurance base |
| Custom | each `.zwo` in `workouts/` next to the settings file, file-name order |

Workout focus is `Shell.course_index`, the same field the course
picker uses (`shell.rs` 767 and 1035).

### Progress — `Screen::Progress`

The shell list is one blank row per badge (`game.rs` 2160–2167). The
painted page is `progress_page` (`game.rs` 4296–4333): one totals
block, then the x count badges in
[`crates/pp-arcade/src/profile.rs`](../crates/pp-arcade/src/profile.rs)
`CATALOG` (lines 186–327).

Totals format:

```text
{rides} rides    {km} km    {m} m up
{clock}    {fish} fish    {n} day streak
```

The clock is `format_clock` (`pp-view` `format.rs` 120–122), which is
`minutes:seconds` with minutes unwrapped. A 51 h 47 m total prints
`3107:00`.

| Order | Badge |
| --- | --- |
| 1–7 | First splash, Round the mountain, 10 km, 50 km, 100 km, 500 km, 1,000 km |
| 8–10 | Glacier line, High country, Above Everest |
| 11–14 | A handful, A shoal, The school, Clean line |
| 15–18 | Three days, One week, A month, Every road |
| 19–20 | Segment record, One hour |

The paint pool is 24 (`screens.rs` 261). Earned badges append `    ✓`.
Descriptions are one caption line with no autowrap (`BadgeBlock`,
`screens.rs` 1701–1702).

### Metrics — `Screen::Metrics`

`metrics_rows` (`shell.rs` 1890–1952). Focus starts at 0, which is the
`Totals` header. Section headers are uppercase in the paint
(`screens.rs` 855–856). Cap is `METRICS_ROW_CAP` 48 (`shell.rs` 153);
past that, `cap_metrics_rows` (1637–1641) keeps 47 rows and appends
`More` / `Some saved lines are not shown.`

| Section | Rows |
| --- | --- |
| Totals | header, then Rides, Distance, Time, Ascent, Fish, Golden fish, Best combo, Streak, Record rides |
| Physiology | only when a coach snapshot is loaded: header, Profile, Critical power, peak lines (`Peaks 5s / 1m`, `Peaks 5m / 20m`, or `Peak power`), Heart zones as `{LTHR\|HRR\|Max HR} ({z1}/{z2}/{z3}/{z4})` (`shell.rs` 1538–1543) |
| Routes | header, then one row per remembered route, or `None yet` |
| Records | header, then per record a header (name and length) and one row per effort, plus Standing start when set, or `None yet` |

The Godot pool matches the cap: `screens.rs` 291, `for index in 0..METRICS_ROW_CAP`.

### Trends — `Screen::Trends`

`trends_rows` (`shell.rs` 1816–1885), same 48-row cap.

| Section | Rows |
| --- | --- |
| Chart | not a row. `trends_chart` (`shell.rs` 1763–1811) keeps the last 10 rides (`len.min(10)` at 1775). Drawn by `TrendChart` at 480×156 (`screens.rs` 1287–1288) |
| Trend summary | header, Trend, then Avg power, Avg load, Aerobic EF, Avg heart rate, Recent volume, Recent climbing when the numbers exist. Empty: `Status` / `Finish 2 rides to unlock trends` |
| Recent rides | header, then up to 12 rides, newest first (`take(12)` at 1873), or `No rides yet`. Detail is watts, optional bpm, distance (`recent_ride_detail` 1739–1758) and is cut at 28 characters |

Focus starts on the `Trend summary` header.

### Ride together

Page enum: `together.rs` 74–85. Solo/no-Steam caps show two hub rows
(`hub_actions` 1470–1483).

| Page | Rows in a solo/no-Steam run | Rows when Steam is up |
| --- | --- | --- |
| Hub | `Host on this network`, `Join an address`. Detail: `Steam is not running. You can still host on this network or join an address.` (`STEAM_DOWN_DETAIL`, line 46) | `Host a ride`, `Friends riding`, `Find a ride`, `Ride now`, and `Join an address` when direct connect is also on |
| Friends | one row per friend name. Empty detail: `No friends are riding.` | same |
| Find | course name, detail `{Ride\|Race} · {riders}/{capacity}`. Empty detail: `No open rides.` | same |
| Address | one row, the address (`127.0.0.1` at start). Caret is `TogetherView.cursor`. Bad text sets `Enter an address like 192.168.1.20 or 192.168.1.20:7979.` | same |
| Lobby | one row per rider, then Jersey, Course, Mode, Visibility (`This network` without Steam), Laps only in a race, Bots, Fish, Powerups, Trainers only, Invite only with Steam, Start only for the host while gathering, Leave group (`lobby_items` 1537–1560, labels 1570–1627) | Invite row included |

### Summary — `Screen::Summary`

Actions (`shell.rs` 671–677 and `set_summary_extra` 502–512):

| Index | Label | When |
| --- | --- | --- |
| 0 | Ride again | always |
| 1 | Back to title | always |
| 2 | Open rides folder | always |
| 3 | Upload to Strava | Strava upload offered |
| 3 or 4 | `Use {watts} W as FTP` | ramp-test FTP offered |

Figures are a second list, painted by `summary_figures` (`game.rs`
4120–4182) into 14 labels allocated at `screens.rs` 302–308. Those
labels are siblings of the row scroller, not children of it (`box_.add_child`
at 307). Base figures, in order: Time, Distance, Climbing, Average
power, Best power, Average speed, Laps, Fish, Best combo. Then, when
present: Workout, Estimated FTP, Cardiac drift, and one row per
segment. Anything past label 13 is not drawn (`paint_figures`
1117–1126).

`list_budget` reserves `36 × 6` px when any figure is visible
(`screens.rs` 801–808), which is six rows, not the full figure list.

### Confirm dialogs

| Dialog | Owner | Row 0 (initial focus) | Row 1 | Accept confirms on |
| --- | --- | --- | --- | --- |
| End this ride? | `Screen::ConfirmEnd`, `shell.rs` 657–662 | Keep riding | End ride | index 1 (`confirm` 959) |
| Quit Penguin Pass? | `Screen::ConfirmQuit`, `shell.rs` 664–669 | Keep playing | Quit | index 1 |
| Restart the ride? | Settings `Page::ConfirmRestart` | Yes | No | index 0 (`menu.rs` 665) |
| Quit Penguin Pass? | Settings `Page::ConfirmQuit` | Yes | No | index 0 |

Shell confirms use the narrow `screens.rs` card. Settings confirms use
the full settings panel.

## Confirmed bugs and pain points

### A. Order, grouping, and navigation

| Bug | Evidence |
| --- | --- |
| `Quit` is in the middle of the title | `TitleRow::Quit` sits mid-list (`shell.rs` 1168). `02-title-bottom.png` focuses Trends underneath it. |
| `Quit` and `Restart ride` are in the middle of Settings | `MainRow` 16 and 17 (`menu.rs` 97–99). Both show on `15-settings-mid.png`. Restart is reachable from the title because Title → Settings calls `open_main` (`shell.rs` 810–813). |
| Settings is one flat list of x count rows | `MainRow::ALL` (`menu.rs` 81–112). No group headers. |
| Pause shows workout controls on a free ride | `pause_row_kinds` always extends Intensity −5%, Intensity +5%, and Skip interval (`shell.rs` 1225–1231). `22-pause-bottom.png` is that free-ride pause. Accept still sends `WorkoutBias` / `SkipWorkout` (`shell.rs` 903–905). |
| `End ride` sits above Progress and the workout rows | Same function: End ride, then Progress, then the intensity rows (`shell.rs` 1226–1230). `21-pause-top.png`. |
| Trainer and Heart rate Back open Settings at row 0 | Pairing Back (`menu.rs` 498–501) and Heart Back (526–528) set `Page::Main` and `index = 0`. They do not close the menu and they do not restore the title or pause row that opened them. Cast Back is the exception: it returns to index 29. |
| Heart rate pairing is missing from Settings | `MainRow` has Resting HR, Max HR, and Threshold HR only. The strap list is `Page::Heart`, opened from the title and pause rows (`shell.rs` 804–808 and 873–877). |
| Progress is on Pause; Metrics and Trends are title-only | Pause has `PauseRow::Progress` and no metrics or trends arm (`shell.rs` 1196–1208). |
| Pause → Invite opens the Ride Together hub | `ShellEffect::NetInvite` is handled by `open_together()` (`game.rs` 2100–2102). It does not call a Steam invite overlay. The hub Invite row is a different control, on the lobby, and only when Steam is up (`together.rs` 1553–1555). |
| Riders → Back focuses Resume | `net_riders_command` sets `pause_index = 0` (`shell.rs` 918–920). |
| Confirm actions are ordered two different ways | Shell dialogs put the safe row first and confirm on index 1 (`shell.rs` 657–668 and 959). Settings dialogs put `Yes` first and confirm on index 0 (`menu.rs` 1304 and 665). `20` and `23` versus `24`. |
| Workout footer does not match Accept | Footer `shell.rs` 768 says Accept starts the ride. `workout_command` 1050–1056 selects the workout or plan and sets `Screen::Title`. |
| Course `Direction` pops in and out | `course_picker_shows_direction` (`shell.rs` 337–341) drops the row while Endless Road is focused, so the list length changes under the cursor. |
| Quit is a hardcoded walk of 17 Down presses | `Game::confirm_menu_quit` (`game.rs` 1908–1918) opens settings and sends Down 17 times, then Accept twice. That lands on `MainRow::Quit` only while Quit stays at index 17. |
| Tests pin the same flat indexes | `music_volume_stays_at_index_eleven_for_smoke_navigation` asserts `MusicVolume` is 11 and `CastTv` is 29 (`menu.rs` 1578–1581). `confirm_yes_quits_and_no_returns_and_bluetooth_has_a_plain_hint` assigns `menu.index = 17` (lines 1471 and 1480). |
| Workout and Course share one cursor | Both read `course_index` (`shell.rs` 767 and 1035). Opening one after the other restores the other screen's row. |

### B. Sizing, scrolling, contrast, and visual bugs

Two panels are in use at once.

| Grammar | Geometry | Used by |
| --- | --- | --- |
| `screens.rs` card | Position 24,24 (`screens.rs` 91–92 and 618–623). Row column minimum width 440 (`box_` at 104). Course list clamped to 560–640 (`fit_scrolls` 739–740). Progress, metrics, and the trend chart hardcoded to 480. | Title, pause, course, workout, progress, metrics, trends, summary, shell confirms, ride together |
| `menu.rs` panel | Anchored full rect, insets 36 and 28 (`menu.rs` 66–70). On a 1280×800 frame that is 1208×744. | Every settings page, including Heart rate, Cast, and both settings confirms |

`18-heart-rate.png`, `19-cast-tv.png`, and `24-confirm-restart.png` put
one or two rows in that 1208×744 box.

**Settings opens scrolled past row 0.** `14-settings-top.png` focuses
`Trainer` (`menu_shot.gd` line 133 asks for the prefix `Trainer    `)
while the row is above the viewport. `RideMenu::open` (`menu.rs`
240–244) shows the layer and paints. `paint` calls
`ensure_control_visible` (420–422) and never sets the vertical scroll
to 0. The scroll position from the previous settings visit, or from
that call before the panel has a height, stays put. Horizontal scroll
is `SHOW_NEVER` (line 92). Vertical scroll is left at the Godot default.

**Metrics and Trends (`08`, `09`, `10`).**

- Width is `Vector2::new(480.0, 520.0)` at `screens.rs` 279, then
  `set_custom_minimum_size(Vector2::new(480.0, height))` at 950–951.
  The chart matches at 1288.
- `fit_metrics` turns the vertical scrollbar to `AUTO` when the content
  is taller than the budget (952–957). Detail labels are right-aligned
  and `EXPAND_FILL` with `TRIM_ELLIPSIS` (`style_metrics_detail`,
  1642–1646). The bar draws on top of values. The shot settings set
  `lthr_bpm = 168` (`menu_shot.sh` line 30). `lthr_bounds`
  (`crates/pp-session/src/zones.rs` 42–52) turns that into
  `LTHR (135/150/156/166)`, which is the string
  `coach_heart_zones_detail` prints (`shell.rs` 1538–1543).
- Focus is allowed on section headers. `metrics_index` and
  `trends_index` start at 0 (`shell.rs` 393–396), and row 0 is
  `header_row("Totals")` / `header_row("Trend summary")`. Paint
  uppercases those and still applies `focus_style` (`screens.rs`
  854–873).
- Chart: plot bottom is y=128, top is y=48 (`screens.rs` 1355–1356).
  The FTP dashed line and the `FTP {watts}` label are drawn at
  `ftp_y - 3` (1369–1388). The shot settings set `ftp_w = 250`
  (`menu_shot.sh` line 25), so the label is `FTP 250`. The newest
  shot ride is `average_power_w = 236` (`menu_shot.sh` line 170).
  That watt label is drawn at `y0 - 4` (`screens.rs` 1437–1448), on
  the dashed line and on the EF polyline (1452–1468).
- `list_budget` subtracts 168 px for the chart (`screens.rs` 810–812)
  and the list does not keep a full row clear, so the first Recent
  ride row is cut in half at the bottom of `10-trends.png`.
- Ride detail is cut to 28 bytes in `recent_ride_detail` (`shell.rs`
  1754–1756) and cut again by `TRIM_ELLIPSIS` on the label.

**Workout (`05`, `06`).**

- `paint_workout_bars` (`screens.rs` 1096–1111): height is
  `8 + clamp(value, 0.15, 1.5) * 20`, so a 1.5 sample is 38 px. The
  spark slot is 32 px (`screens.rs` 181). The bar overflows the row.
- Samples at or above 0.91 and below 1.06 use `ui_style::SUN` (1107–1109).
  `focus_style` is opaque `SUN` (`ui_style.rs` 288–291). `Over-unders`
  sits on FTP, so its bars disappear into the focused row on
  `06-workout-bottom.png`.
- `fit_scrolls` forces `SHOW_NEVER` (733–734) and sizes the scroller to
  `min(content, budget)`. The tail is clipped with no bar. From Free
  ride plus x count plans plus the x count built-ins, about x count rows
  sit past the fold, and the row under `Pyramid` is sliced.
- The card stays top-left and grows to the row width, so the workout
  name, the detail, and the bars do not share a column.

**Course (`03`, `04`).**

- Same `SHOW_NEVER` (733–734). `04-course-bottom.png` cuts `Endless
  Road` and `Penguin Pass` through the middle of the row.
- The focused row inserts a 168×102 map (`screens.rs` 1173–1174 and
  1059–1077). `fit_scrolls` then changes the scroller height (744–746),
  so the list jumps as you move.

**Progress (`07`).**

- Width 480 (`screens.rs` 247 and 773–774).
- Constructed with `SHOW_NEVER` (250–252). `fit_progress` (756–781)
  stops adding badges once the next badge would pass the budget, so
  the capture shows about x count badges and never enables
  a scrollbar.
- `paint_progress` (968–1000) recolors the title (`SUN` when selected,
  `GOOD` when earned) and does not set `focus_style`. On
  `07-progress.png` the focused badge has no row highlight.
- Totals use `format_clock` (`game.rs` 4307). The shot profile sets
  `time_s = 186420` (`menu_shot.sh` line 186). `format_clock_whole`
  (`format.rs` 120–122) prints that as `3107:00`. The same duration
  through `format_elapsed` (`format.rs` 62–72) is `51:47:00`.
- `BadgeBlock` blurb (`screens.rs` 1701–1702) has no autowrap. Course
  descriptions do (`WORD_SMART` at 216). Badge text runs out of the
  480 px column.

**Summary (`25`).**

- Figures are outside `RowScroll` (`screens.rs` 302–308).
- Fourteen labels. `paint_figures` hides the rest (1117–1126). A
  multi-segment ride, a workout result, and cardiac drift overflow
  that pool. `summary_rows` in `shell.rs` 1586–1634 builds the same
  facts with no cap; the paint is what drops them.
- `fit_card` (1004–1007) sizes the card to its minimum, so the block
  can extend past the 800 px frame. There is no scroll for the figures.

**Formatting.**

| What | Where |
| --- | --- |
| `Cast to TV: Off` uses a colon | `cast_main_line`, `menu.rs` 1079. Cast quality repeats it (`cast_view` 586). Other settings values use four spaces (`main_view` 697–747). |
| Pause `Trainer` has no status | `pause_rows` passes `""` (`shell.rs` 1244). The title row passes the trainer string (1183). |
| Arrows only on some steppers | Rider, Kit, Time of day, Weather, Other riders (`menu.rs` 709–738). |

**Silent caps.**

| Cap | Where | Effect |
| --- | --- | --- |
| `ROW_POOL = 32` | `screens.rs` 21, loop 164 | Title, pause, course, workout, summary actions, and together rows past 32 are not drawn. |
| `MAIN_ROW_COUNT` | `menu.rs` 131, pool in `pp-godot` `menu.rs` 99–102 | A pairing list longer than x count devices is cut. The disconnect row shares that pool. |
| 24 badge blocks | `screens.rs` 261 | Badge 25 and later are not drawn. The badge catalog is x count. |
| 14 summary figures | `screens.rs` 302 | Extra segment and workout lines are dropped. |
| `METRICS_ROW_CAP` 48 | `shell.rs` 153 and 1637–1641 | Metrics and trends append `More` and drop the rest. |
| Recent rides 12, chart 10 | `shell.rs` 1873 and 1775 | Older rides never appear. |
| Address detail cut at 28 chars | `shell.rs` 1754 | Stacks with the label ellipsis. |

## Proposed target menu architecture

**Accepted and shipped (Phases 1–3).** Kept here as the design record. Names
below are what players see today. Details stay on the right of the row, in the
same `ShellRow` / settings line each screen uses.

### Title

Quit is last. Ride setup is together. Stats are together.

| # | Label | Detail |
| --- | --- | --- |
| 1 | Start ride | |
| 2 | Course | active course |
| 3 | Workout | `Free ride`, or the active workout or plan |
| 4 | Rider & bike | `{rider} · {kit}` |
| 5 | Ride together | |
| 6 | Trainer | live status |
| 7 | Heart rate | live status |
| 8 | Progress | |
| 9 | Metrics | |
| 10 | Trends | |
| 11 | Settings | |
| 12 | Quit | |

Stats choice, pick one before coding:

- Keep Progress, Metrics, and Trends as separate rows, in that order.
  Same screens as today, reached from the title and from pause.
- Or fold them into one `Rider stats` row that opens a hub with
  Progress, Metrics, and Trends tabs. Pause then has one stats row too.

### Rider & bike

Title row, after Workout. Detail is `{rider} · {kit}`. Cosmetics only.
`Rider weight`, `Bike weight`, `FTP`, and the heart-rate zones stay
under Settings → Rider and zones. Layout is the left panel in
[menu_style_guide.md](menu_style_guide.md): x 40, y 92, width 460,
light or zero scrim, so the live rider and bike stay in full view on
the right while the rows cycle.

**Today**

| Row | Control |
| --- | --- |
| Rider | step, arrows |
| Kit | step, arrows |
| Bike | step, arrows. `BikeKind` variants (Outrun Light-Cycle still planned) |

**R1–R4** (see phase table in [rider-direction.md](rider-direction.md))

| Phase | Planned | On **Rider & bike** today |
| --- | --- | --- |
| R1 | `BikeKind` frame variants | **Done** — All-Rounder, Aero, Gravel, Classic Steel, TT |
| R2 | Expanded human cast, helmets, kit patterns | **Done** |
| R3 | Emperor Penguin; `Bot riders` Classic / All | **Done** |
| R4 | Goblin, Orc, Yeti, Cyber-Rider; TT; Outrun Light-Cycle | **Partly done** — all riders and TT ship; **Outrun Light-Cycle** still planned |

Bikes and riders stay cosmetic. Watts, weight, CdA, Crr, FIT, Strava,
and multiplayer fairness do not follow an unlocked frame or species.

### Pause

End ride is last. Rows that do not apply are absent, not disabled.

| # | Label | When |
| --- | --- | --- |
| 1 | Resume | always |
| 2 | Intensity −5%, Intensity +5%, Skip interval | only while a workout is running |
| 3 | Riders, Invite, Leave group | only in a group. Invite only when Steam can invite, and Accept opens the Steam invite UI (`ShellEffect::NetInvite`), not the hub |
| 4 | Trainer | always, with the same status string as the title |
| 5 | Heart rate | always, with live status |
| 6 | Settings | always |
| 7 | Progress | always. If stats become one hub, this row is that hub |
| 8 | Restart ride | solo only. This row leaves Settings |
| 9 | End ride | always. Confirm stays `Keep riding` / `End ride` |

### Settings

Grouped categories replace the flat x count-row list. `Quit` and `Restart ride` are
not in Settings. Heart rate (the strap list) is. Back from a subpage
returns to the row that opened it, and Back from a page opened by the
title or pause returns to that screen.

**Hardware**

| Row | Control |
| --- | --- |
| Trainer | opens the trainer list |
| Resistance follows the road | toggle |
| Trainer difficulty | step, with percent |
| Heart rate | opens the strap list |
| Zwift controllers | toggle |
| OpenBikeControl | toggle |

**Rider and zones**

Physics and physiology. `Rider`, `Kit`, and `Bike` live on `Rider & bike`.

| Row | Control |
| --- | --- |
| Rider weight | step |
| Bike weight | step |
| FTP | step |
| Resting HR | step, Auto when unset |
| Max HR | step, Auto when unset |
| Threshold HR | step, Auto when unset |

**World and ride**

| Row | Control |
| --- | --- |
| Time of day | step, arrows |
| Weather | step, arrows |
| Other riders | step, arrows |
| Fish and powerups | toggle |
| Ghost | toggle |

**Audio and display**

| Row | Control |
| --- | --- |
| Full screen | toggle |
| Music volume | step |
| Ambient sound | step |
| Sound effects | step |
| Rider breathing | toggle |
| Music folder | opens the folder picker |

**Connected and files**

| Row | Control |
| --- | --- |
| Companion dashboard | toggle |
| Cast to TV | opens the Cast page. Value uses the same four-space gap as the other rows (`Cast to TV    Off`) |
| Strava | connect or disconnect |
| Strava auto-upload | toggle |
| Open rides folder | opens the folder |

Subpages stay: Trainers, Heart rate, Cast to TV. Confirms for restart
and quit move to the pause and title rows. If a confirm is still drawn
by the settings painter, it uses the same compact dialog as `Keep
riding` / `End ride`, with the safe row first.

### Shared layout this architecture assumes

One centered panel for shell screens and settings. `Rider & bike` is
the left panel (x 40, y 92, width 460) with a light or zero scrim so
the live rider and bike stay in view on the right. Safe confirm
actions are the first row. Lists scroll, and the scrollbar has a gutter
so values stay fully visible. Focus skips section headers. Course keeps
a fixed preview pane so the list height does not change. Workout bars
fit the row and stay readable on the focus color.

## Phased implementation checklist

Do the phases in order. A later phase assumes the earlier one is in
the tree and the captures have been re-shot.

### Phase 1: Immediate bugs and safety

- [x] Settings opens with vertical scroll at 0 and the focused row in view. Reset scroll in `RideMenu::open` / `paint` (`pp-godot` `menu.rs` 240–244 and 420–422). `14-settings-top.png` must show `Trainer` at the top of the list.
- [x] Workout zone bars stay visible on a focused row. `SUN` bars (`screens.rs` 1107–1109) need a color that is not the focus fill (`ui_style.rs` 290). Check `Over-unders` on a re-shot `06-workout-bottom.png`.
- [x] Settings confirms use the safe row first, matching `Keep riding` / `End ride` (`shell.rs` 657–668). `Yes` at index 0 (`menu.rs` 1304 and 665) becomes the second row. Draw the dialog as a compact card, not the 1208×744 panel. Re-shot `24-confirm-restart.png`.
- [x] Progress totals use `format_elapsed` (`format.rs` 62–72) instead of `format_clock` (`game.rs` 4307). `07-progress.png` shows `h:mm:ss` (`51:47:00` for that profile, not `3107:00`).
- [x] `Cast to TV` uses the four-space value gap (`menu.rs` 1077–1088 and `cast_view` 586). Re-shot `16-settings-bottom.png`.
- [x] Pause `Trainer` shows the same status string as the title (`shell.rs` 1244 versus 1183). Re-shot `21-pause-top.png`.
- [x] `ShellEffect::NetInvite` opens the Steam invite UI (`game.rs` 2100–2102). It must not call `open_together()`.
- [x] `Screen::NetRiders` Back restores the Riders row (`shell.rs` 918–920), not Resume.

### Phase 2: Sizing, layout, and scroll

- [x] Metrics and Trends use a wide centered column. Skip focus on section headers (`Totals`, `Physiology`, `Routes`, `Records`, `Trend summary`, `Recent rides`). Leave a gutter between the value and the scrollbar (`screens.rs` 1642–1646 and `fit_metrics` 941–966).
- [x] Trend chart: separate the watt label, the `FTP {n}` label, the dashed line, and the EF sparkline (`screens.rs` 1369–1468). Keep a full Recent ride row above the bottom edge (`list_budget` 810–812).
- [x] Stop cutting ride details at 28 characters (`shell.rs` 1754–1756) once the column is wide enough to show them. One truncation path only.
- [x] Workout: wide layout with the name, the detail, and the bars in stable columns. Vertical scrollbar visible. Bar height fits the 32 px slot (`screens.rs` 181 and 1096–1100). Re-shot `05` and `06`.
- [x] Course: fixed preview pane, so selecting a row does not change list height (`paint_course_overviews`, `screens.rs` 1059–1077). Vertical scrollbar visible. `Direction` stays put instead of being inserted and removed (`shell.rs` 337–341). Re-shot `03` and `04`.
- [x] Progress: wide column, visible scrollbar, focus panel on the selected badge (`paint_progress`, `screens.rs` 968–1000), wrapping descriptions (`BadgeBlock` 1701–1702). All x count badges reachable. Re-shot `07`.
- [x] Summary figures scroll with the actions, or in their own scroller. Remove the 14-label cap (`screens.rs` 302–308 and `paint_figures` 1117–1126). The card stays inside 1280×800. Re-shot `25`, plus a multi-segment fixture if the short ride cannot fill the list.
- [x] Replace the fixed pools (`ROW_POOL` 32, settings row pool of `MAIN_ROW_COUNT`, 24 badges) with lists that grow with the data, or document a single cap that shows a `More` row the way metrics already does.

### Phase 3: Menu reorganization and navigation stack

- [x] Reorder the title to the accepted list (`Start ride`, `Course`, `Workout`, `Rider & bike`, `Ride together`, `Trainer`, `Heart rate`, `Progress`, `Metrics`, `Trends`, `Settings`, `Quit`). Quit last. Update `TitleRow::ALL` (`shell.rs` 1161–1173) and `title_rows`.
- [x] Add the `Rider & bike` screen. Detail `{rider} · {kit}`. Rows: `Rider`, `Kit`, `Bike`. R1–R3 and most of R4 from [rider-direction.md](rider-direction.md) are in the tree; **Outrun Light-Cycle** is still outstanding. Left panel x 40, y 92, width 460, light or zero scrim.
- [x] Reorder pause. Workout rows only while a workout is active. Group rows only in a group. Restart ride on the solo pause, not in Settings. End ride last. Update `pause_row_kinds` (`shell.rs` 1211–1232).
- [x] Split Settings into x count groups. Remove `MainRow::Quit` and `MainRow::RestartRide`. Remove `Rider` and `Kit` (they live on `Rider & bike`). Add a Heart rate row that opens `Page::Heart`. Rider and zones keeps weight, FTP, and heart-rate zones.
- [x] Give every subpage a `return_to` (screen plus row). Trainer, Heart rate, and Cast Back return there. Title → Rider & bike → Back returns to the title `Rider & bike` row. Title → Trainer → Back returns to the title Trainer row. Pause → Settings → Back returns to the pause Settings row.
- [x] Draw shell screens and settings in one centered panel. `Rider & bike` uses the left 460 px panel. Retire the split between the 24,24 card and the 1208×744 box.
- [x] Delete the hardcoded walks: `confirm_menu_quit`'s 17 Down presses (`game.rs` 1915–1917) and the index asserts at `menu.rs` 1471, 1480, and 1578–1581. Navigate by `MainRow::Quit` / `MainRow::from_index`, or drop the path if Quit no longer lives in Settings.
- [x] Give Workout its own focus index. Stop sharing `course_index` with the course picker (`shell.rs` 767 and 1035).
- [x] Make the workout footer match Accept (`shell.rs` 768 and 1043–1056).
- [ ] If the stats hub was chosen over separate Progress / Metrics / Trends title rows, add that hub in `pp-view` first and paint it from the existing progress, metrics, and trends paths.

### Phase 4: Test and visual verification

- [x] Update `pp-view` unit tests for the new title order, the `Rider & bike` rows, pause conditions, settings groups without `Rider` and `Kit`, confirm order, and progress clock.
- [x] Update `godot/tests/smoke.gd`, `godot/tests/shot.gd`, and `godot/tests/menu_shot.gd` so scripted Down counts follow the new indexes. Add a `menu_shot.gd` capture for `Rider & bike`: left panel, live rider on the right, focus cycling `Rider`, `Kit`, and `Bike`.
- [x] Run `./x typecheck`, `CRATE=pp-view ./x lint`, `rustfmt --check` on touched files, and `pp-view` menu/shell tests (all pass; unrelated pre-existing working-tree issues remain in `pp-view::relief` tests, `pp-godot::mesh_util` dead code, and `pp-godot::world/landmarks.rs` formatting).
- [ ] Run `./x smoke` when validating load budgets. The prior debug-build blocker (`ready=12754 ms` on a **25 km** flagship Penguin Pass) is **obsolete**—the course is **16.5 km** now. This doc does not record a current `ready_ms`; run smoke and read the log locally.
- [x] Run `./godot/tests/menu_shot.sh` and visually inspect all x count PNGs in `target/shots/menus/` against [`docs/menu_style_guide.md`](menu_style_guide.md) (all x count verified at 1280×800; exit 0).

## Verification

`menu_shot.gd` `_commands` saves x count frames at 1280×800. `menu_shot.sh` verifies all x count exact `MENU_SHOT` log lines and PNGs (`exit 0`). New frames are `06b-rider-bike` (`screen=rider-bike menu=Settings`) and `26-pause-workout` (`screen=pause menu=Settings`). `24-confirm-restart` is `screen=confirm-restart menu=Settings`.

Phases 1–3 are implemented and visually verified across all x count screenshots: title order with Quit last and no stray scrollbar, the Rider & bike left 460 px panel over the live 3D rider, two-pane Course picker (`1100 × 668`) with full course names and fixed preview, Workout dark-pill zone bars and matching footer, full-width Metrics and Trends (`960 px`) with non-focusable section headers and full-width `TrendChart`, Progress clock `51:47:00` with focus highlight, contextual Pause rows (free ride vs. workout), x count grouped Settings sections with scroll reset to 0, direct Back from Title/Pause into Trainer and Heart rate, centered Trainers / Heart rate / Cast to TV panels, safe-first 560 px confirms, growing row pools, and scrollable Summary figures. The 17-Down quit walk and `set_save_error` are gone.

Still open:

- **Optional stats hub** — Phase 3 left separate Progress, Metrics, and Trends title rows; folding them into one **Rider stats** hub was not chosen.
- **Multiplayer menu shots** — `menu_shot.sh` still skips Friends, Find, and `Screen::NetRiders`; capture with Steam or an in-group ride before calling those states visually signed off.
- **Outrun Light-Cycle** — R4 bike variant for the hidden Synthwave course ([`rider-direction.md`](rider-direction.md)); **Rider & bike** already exposes the shipped cast and frames.
- **`./x smoke`** — unchecked in Phase 4; old 25 km timing must not be treated as current (see Phase 4 item).
