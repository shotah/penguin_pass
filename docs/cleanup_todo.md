# Cleanup todo

Re-validated 1 Dec 2026 (original inspection 28 Nov 2026). File lengths
in the tables below are `x length` so this doc does not stale when files
grow. Dead code is resolved. This is a backlog for splits and
deduplication.

Rust has no base classes. The shared-code items below mean one type,
one trait, or one helper, in the crate that already owns the job.

## Verdict

Dead code is **resolved (1 Dec 2026)**. All four dead-code items were
removed today.

The shipped ride compiles and calls the HUD, the session, and the
landmark models.

Multiplayer (`pp-net`, `pp-steam`, `pp-session/src/room.rs`,
`pp-view/src/together.rs`) is **wired into the game**, not reserved or
uncalled:

- `pp-net` implements `DirectLobby` (`direct.rs`) and LAN discovery
  (`lan.rs`).
- `pp-steam` implements `SteamLobby` behind `STEAM=1` (not yet run
  against a live Steam client, per `AGENTS.md`).
- `pp-session/src/room.rs` has `MemoryLobby`, and `Session` owns lobby
  and room.
- `pp-godot` (`game.rs`, `screens.rs`, `hud.rs`, `bots.rs`,
  `launch.rs`) opens `Together`, draws the hub/lobby/address screens
  (`Screens::show_together`), draws the group ride HUD, and renders
  human peer tags.

`EndlessRoute` is wired: course catalog, `Ride::on_path`, Godot chunk
streaming (`build_endless`), and structured workouts
(`on_ride_start_endless`). Endless rides still skip landmarks, bots
(`peloton = None`), and segments/arcade (`run = None`).

Remaining backlog: module splits (several files grew since 28 Nov),
embedded GLSL/HTML strings, and shared-code deduplication.

`together.rs` is Rust only. It does not embed HTML, JavaScript, or
CSS. The mix of languages is elsewhere: GLSL string literals in the
Godot world modules, and HTML string literals in `pp-strava`.

## Dead code — resolved (1 Dec 2026)

All items below were removed 1 Dec 2026.

### `crates/pp-godot/src/world/landmarks.rs`

Removed `#![allow(dead_code)]`, `slope_at`, all x count unused box-mesh
builders (`build_waterfall`, `build_village`, `build_cross`,
`build_turbines`, `build_lake`, `build_pylons`, `build_herd`,
`build_arch`, `build_temple`, `build_oasis`, `build_dish`, `build_wreck`,
`build_cactus`, `build_horn`, `build_butte`), plus `add_horizon`
(superseded by `terrain.rs::emit_horizon`) and the unused
`horizon_anchor` import that became visible once `#![allow(dead_code)]`
was dropped. Kept `water_material`, `smoke_material`, `blade_mesh`,
`sail_mesh`, `quad`, `push_tri`, and the four shader strings. File
dropped to x length.

### `crates/pp-world/src/heightfield.rs`

Removed unused `blend_w` and `blend_y` fields, their allocations, and
the `d < 120.0` accumulation block in `Field::new`.

### `crates/pp-world/src/ground.rs`

Moved `height_along` and `chain_length` into `#[cfg(test)] mod tests`
and dropped `pub` and `#[allow(dead_code)]`.

### `crates/pp-godot/src/hud.rs`

Removed both stale `#[allow(dead_code)]` attributes on `RideHud::present`
(called at `game.rs:1576`) and `RideHud::set_pad_badge` (called at
`game.rs:1582`), plus the orphaned pause-hint doc line above
`set_pad_badge`.

Only remaining `allow(dead_code)` / `allow(unused_*)` in `crates/` are
intentional: `crates/pp-godot/src/hud.rs` line 22
`#[allow(unused_imports)]` and `crates/pp-rider/src/pose.rs` lines 159
and 173 `#[cfg_attr(not(test), allow(dead_code))]`. Still no `todo!`,
`unimplemented!`, or `FIXME` in `crates/`.

## Multiplayer status (wired — formerly reserved)

Do not delete these. They are live multiplayer code.

| What | Where | What calls it today |
| --- | --- | --- |
| `pp-net` | `crates/pp-net/` | `DirectLobby` (`direct.rs`), LAN discovery (`lan.rs`). Session and tests. Godot opens a room through the session. |
| `pp-steam` | `crates/pp-steam/` | `SteamLobby` behind `STEAM=1 ./x build`. Not yet run against a live Steam client. |
| Session room | `crates/pp-session/src/room.rs` | `MemoryLobby`, `Session::host_room`, `join_room`, `tick`. Godot and tests. |
| `Together` | `crates/pp-view/src/together.rs` | Godot (`Screens::show_together`, group HUD, peer tags). Wired before splitting; file grew to x length. |

`AGENTS.md` lists `pp-net`, `pp-session/src/room.rs`, and
`together.rs`. `docs/multiplayer.md` has design and status.

## Module layout

A short `#[cfg(test)]` module at the bottom of a file matches the rest
of this repo. The problem is a production module that is also a second
program, with the tests glued on the end.

Inline tests are fine under about 200 lines. Past that, move them to
`tests.rs` beside the module, the way `pp-rider`, `pp-bots`, `pp-net`,
and `pp-strava` already do.

### Bad

| File | Length | Production | Tests start | What to split |
| --- | --- | --- | --- | --- |
| `crates/pp-session/src/session.rs` | x length | `impl Session` at 350 | x length | See the method groups below. |
| `crates/pp-godot/src/game.rs` | x length | `INode3D` 142, `impl Game` 551 and 1453 | none | Free view adapters from `menu_snapshot` at 3663. |
| `crates/pp-view/src/together.rs` | x length | live in Godot; types, state machine, rows | x length | Directory `together/`. |
| `crates/pp-godot/src/hud.rs` | x length | HUD, console board, elevation strip, ride chrome | none | One file per painted surface. |
| `crates/pp-godot/src/world/landmarks.rs` | x length | model spawn plus four GLSL shaders | none | Move shaders out. |

`session.rs` methods, grouped by the job they already do. The private
half from `apply_sim_power` through `reap_drops` is link observation,
the physics step, the dashboard thread, and deferred drops.

| Group | Methods | Home that already exists, or a new file under `session/` |
| --- | --- | --- |
| Tick | `tick`, `tick_ready`, `send_grade`, `apply_sim_power` | Keep on `Session`. This is the frame API. |
| Trainer link | `start_scan`, `discovered`, `connect`, `disconnect`, `auto_connect`, `pairing`, `search_again`, `observe_link`, `poll_auto`, `note_link_events`, `connection` | `pp-session` already has `link.rs` and `connection.rs`. The scan and connect methods can move behind those. |
| Heart rate | `set_heart_rate_factory`, `heart_rate_entries`, `connect_heart_rate`, `forget_heart_rate`, `heart_rate_state`, `heart_rate_name`, `open_heart`, `disconnect_heart`, `note_heart_events`, `with_strap_heart` | `heart.rs` already owns the strap. These are pass-throughs on `Session`. |
| Course pick | `course`, `set_course`, `course_catalog`, `register_routes`, `reroll`, `set_course_reversed`, `reload_course_direction`, `commit_course`, `active_course_label`, `active_course_label_with_direction`, `active_theme_name`, `active_mood_name`, `active_is_solitary` | `course_sel.rs` already owns the catalog. |
| Keyboard rider | `nudge_sim_power`, `set_sim_power`, `sim_power_w`, `virtual_gear`, `shift_virtual_gear` | Stay small, or sit next to `pp-view` power only as a session store. The watts stay on `Session`. |
| Arcade, workouts, Strava | `play`, `profile`, `set_lane_position`, `activate_powerup`, `workouts`, `select_workout`, `set_workout_bias`, `skip_workout_step`, `accept_ramp_ftp`, `begin_strava_connect`, `upload_last_ride_to_strava`, and the other Strava methods | `play.rs` and `group.rs` already own the state. `Session` should keep a thin forwarder. |
| Dashboard | `push_dashboard_course` and the thread helpers from `lock_dash` | A `dash.rs` next to the cast types. The frame still must not wait on the thread. |
| Summary and files | `summary`, `end_ride`, `ride_ended`, `rides_dir`, `last_saved_ride`, `save_settings` | `stats.rs` and `settings.rs`. |
| Tests | the module at x length | `session/tests.rs` or `crates/pp-session/tests/`. |

`together.rs` methods — split into `together/` when opened:

| Lines | Methods | Proposed file |
| --- | --- | --- |
| types | `NetCaps`, `Page`, `Mode`, `LobbyModel`, `TogetherView`, `NearbyInput`, `NetNotice` | `together/types.rs` |
| machine | `Together::new`, `set_friends`, `set_rides`, `set_lobby`, `handle`, `view`, hub and lobby activate, address commands | `together/machine.rs` |
| ride chrome | `nearby`, `riders_chip`, `toast`, `result_line`, `dropout_line`, `result_clock`, `align_distance` | `together/ride_chrome.rs` |
| rows | `hub_rows`, `lobby_rows`, `lobby_row`, `names_to_rows`, `ride_rows`, `move_selection` | `together/rows.rs` |
| address | `valid_address`, `valid_port`, `valid_ipv4`, `valid_octet`, `cycle_symbol`, `pop_char`, `replace_char` | `together/address.rs` |
| tests | from x length | `together/tests.rs` |

`game.rs` free functions that build view data, from `menu_snapshot` at
3663:

`menu_snapshot`, `summary_figures`, `workout_plans`, `workout_detail`,
`theme_display_label`, `mirrored_profile`, `profile_elevation`,
`sample_bars`, `progress_page`, `ride_chrome`, `place_ghost`,
`parse_time`, `parse_weather`, `power_code`, `pad_badge`, `zwift_word`,
`preview_fish`, `pose`.

`summary_figures` and `ride_chrome` belong next to `pp-view` (the strings
and the numbers). `pose` and `place_ghost` stay in `pp-godot` because
they build engine positions. A `game/adapters.rs` is enough until a
view function has a unit test to host.

### Watch

These are one job each, and they are large. Split when the next change
opens them. Do not start a drive-by rewrite.

| File | Length | Note |
| --- | --- | --- |
| `crates/pp-trainer/src/session.rs` | x length | FTMS session state machine. Different type from `pp_session::Session`. The shared name is the layout bug. |
| `crates/pp-course/src/course.rs` | x length | Parse, builtins, and `include_str!` of route JSON. |
| `crates/pp-view/src/shell.rs` | x length | Title, pause, summary, course list. |
| `crates/pp-net/src/room.rs` | x length | `HostRoom` and `ClientRoom` together. Tests in `tests.rs`. `pp-session` calls this. |
| `crates/pp-session/src/settings.rs` | x length | Schema plus load and save. |
| `crates/pp-session/src/play.rs` | x length | Segments, ghost, fish, badges. Documented owner. |
| `crates/pp-arcade/src/profile.rs` | x length | Badge profile and TOML. |
| `crates/pp-godot/src/screens.rs` | x length | Shell overlay plus `RouteMap`. Draws `Together`. |
| `crates/pp-trainer/src/ble.rs` | x length | BlueZ trainer session. Expected size. Share helpers with `heart_ble.rs` (below). |
| `crates/pp-arcade/src/fish.rs` | x length | Fish field. |
| `crates/pp-view/src/sound.rs` | x length | Mix, cue, director, and demo in one file. |
| `crates/pp-world/src/planner.rs` | x length | Chunk planner. One job. |
| `crates/pp-view/src/music.rs` | x length | Director, folder scan, and manifest JSON. |
| `crates/pp-record/src/fit.rs` | x length | FIT encoder and the file write. |
| `crates/pp-view/src/menu.rs` | x length | Settings state machine and row text. `pairing_command` and `heart_command` are the same list walk. |
| `crates/pp-strava/src/lib.rs` | x length | Link, OAuth poll, background thread. |
| `crates/pp-ftms/src/fec.rs` | x length | One protocol. Fine until a second feature lands in the same file. |
| `crates/pp-segments/src/segment.rs` | x length | Detection plus a long inline test module. |
| `crates/pp-record/src/recorder.rs` | x length | Sample timing and the summary. |

`pp-view` `shell.rs`, `menu.rs`, `music.rs`, and `sound.rs` should follow
the `together/` split if they are opened for a feature: state machine,
row text, and `tests.rs`.

### Languages in the wrong file

| File | What is embedded | Better home |
| --- | --- | --- |
| `crates/pp-godot/src/world/landmarks.rs` | `WATER_SHADER`, `BLADE_SHADER`, `SMOKE_SHADER`, `SAIL_SHADER` | `godot/assets` shader files, loaded the way models already are, or `include_str!` of a `.gdshader` next to the module. |
| `crates/pp-godot/src/world/terrain.rs`, `scenery.rs`, `atmosphere.rs`, `road.rs` | GLSL in `r#"..."#` | Same treatment, one shader per file, when that module is next edited. |
| `crates/pp-strava/src/pages.rs` | x count HTML documents as Rust strings (x length) | `pages/*.html` plus `include_str!`, matching `pp-cast`. |
| `crates/pp-cast/src/dashboard.html` | x length of HTML and JavaScript | Already the right shape. `http.rs` includes it. Leave it. |
| `crates/pp-workout/src/zwo.rs` tests | Workout XML fixtures | Fine inside tests. Production `.zwo` files already live on disk. |

`together.rs` is not on this list.

### Already a good layout

Leave these alone.

`pp-core`, `pp-controllers`, `pp-cast`, `pp-routegen`, `pp-world`,
`pp-bots`, `pp-rider` (production is split;
`tests.rs` is x length and that is the right place for it).

`pp-view/src/lib.rs` is a flat module list. `hud.rs` (x length), `arcade.rs`
(x length), `hold.rs` (x length), `format.rs`, `prompts.rs`, `extras.rs`,
`controllers.rs`, `power.rs`, and `scatter.rs` are one job each.

Small `pp-session` files are already the right cut: `link.rs`,
`connection.rs`, `heart.rs`, `readout.rs`, `stats.rs`, `events.rs`,
`zones.rs`, `signal.rs`, `trace.rs`.

## Shared code

Each row is the same logic pasted, or two types that will drift now
that multiplayer is wired. Severity is how wrong a ride can look or save
if one copy changes.

### High

**Clock policy is three copies.** `docs/ui.md` says a ride time is
`h:mm:ss` with the hour always present. `format_clock` in
`crates/pp-view/src/format.rs` (line 77) is documented as the summary
clock and prints total minutes (`m:ss`). `summary_figures` in
`game.rs` (line 3702) calls `format_clock` at line 3716 for the Time
figure. `result_clock` in `together.rs` (line 1333) switches to
`h:mm:ss` at 60 minutes, which matches the results paragraph in
`docs/ui.md`. `segment_clock` in `arcade.rs` (line 15) is another
`m:ss`, capped at 24 hours by `sane_seconds` (line 77).
`format_elapsed` caps at a year.

Home: `format.rs`. One `whole_seconds`. `format_elapsed` for ride time.
`result_clock` and `segment_clock` call it. Then point `summary_figures`
at `format_elapsed`, and make the `format_clock` comment match `ui.md`.

**Summary figures skip the format helpers.** `summary_figures`
builds distance, climbing, power, and speed with
`format!`. `ui.md` already specifies one decimal under 100 km/h, two
decimals under 100 km, and an em dash for a missing value. Those rules
live in `format.rs`. The summary should call them.

**Two RNGs that claim to be the same stream.** `crates/pp-bots/src/rng.rs`
and `crates/pp-arcade/src/rng.rs` are the same SplitMix64 plus
xorshift64. The bots file says the stream must match arcade. `pp-arcade`
`Rng` is already `pub` and adds `coin`. Bots should use that type.
`pp-routegen/src/rng.rs` is ChaCha12 and stays where it is. The route
bytes depend on it.

**Lobby types exist twice.** `pp-net` has `Visibility`, `RideMode`,
`Rules`, and `LobbyListing`. `together.rs` has `Visibility`, `Mode`,
`LobbyModel`, and `ListedRide`. Address checks (`valid_address`,
`valid_ipv4`, `valid_port`) live only on the view side. Godot now opens
`Together`, so the duplicate types are live on both sides. The view types
should be a display of the `pp-net` types, not a second definition.

### Medium

**Settings menu walks two lists the same way.** `pairing_command`
(`menu.rs` line 316) and `heart_command` (line 351) both clamp the
index, treat the last row as disconnect or forget, and return to the
main page on Back. One private list helper on `MenuState`.

**Shell, menu, and together each move a cursor.** `shell.rs`
`move_focus` (line 1286) wraps. `together.rs` `move_selection`
(line 1654) does not wrap. The menu clamps inline. The product rules
can stay different. The index math can be one function with a wrap flag
in `pp-view`, next to `hold.rs`.

**Godot paints two menus with the same widgets.** `pp-godot/src/menu.rs`
`RideMenu::new` and `paint`, and `pp-godot/src/screens.rs` `Screens::new`
and `paint`, both build a panel, a scroll, a row of labels, and a focus
style. A row list in `ui_style.rs` (or `ui_rows.rs`) should own that.
`ShellRow` and `together::Row` can stay distinct. They do not have to
become one struct.

**Console text repeats `format.rs`.** `console.rs` `write_power`,
`write_speed`, `write_grade`, and `write_elapsed` (about lines 291–362)
format numbers again so the console can skip a redraw. `write_elapsed`
does not use the em dash path. Call the format helpers and compare the
resulting string.

**BlueZ scaffolding is three copies.** `device_name` and a scan
`resolve` loop:

| Copy | `device_name` | `first_adapter` |
| --- | --- | --- |
| `crates/pp-trainer/src/ble.rs` | 1084 | 946 |
| `crates/pp-trainer/src/heart_ble.rs` | 647 | 577 |
| `crates/pp-controllers/src/ble.rs` | 699 | 664 |

`worker_main` (Tokio runtime, `catch_unwind`) is the same shape in all
three. `join_timeout` is shared by the trainer and the controllers; the
heart strap inlines it in `Drop`. Home: a private module under
`pp-trainer` for `device_name`, `first_adapter`, and the thread spawn.
`pp-controllers` may call that. The heart strap stays its own Bluetooth
session. Only the scaffolding is shared.

**Atomic TOML writes are four copies.** `temp_path` in
`pp-session/src/settings.rs` (839), `pp-segments/src/records.rs` (350),
`pp-arcade/src/profile.rs` (854), and `pp-strava/src/store.rs` (160).
The Strava one uses the process id only. The other three add a
timestamp. `quarantine` in `records.rs` (336) and `profile.rs` (838)
renames a broken file differently.

The load policies also disagree, and that is the part a rider would
notice:

| Loader | Broken file |
| --- | --- |
| `settings::load` | Defaults, file left in place |
| `records::load` | Quarantine, rewrite empty |
| `Profile::load` | Quarantine, save a fresh profile |
| `strava` `store::load` | Defaults, a `corrupt` flag, file left in place |

Home: one helper next to `settings.rs` for the temp path and the
quarantine rename. Document the four policies in `docs/session.md`
before changing any of them.

**Companion dashboard formats numbers in JavaScript.**
`crates/pp-cast/src/dashboard.html` has `formatPower`, `formatGrade`,
`formatKm`, `formatElapsed`, and `gradeColor`. They mirror `format.rs`
and `grade_rgb`. Keep the JavaScript. Add a note in `docs/dashboard.md`
that those functions must match `format.rs`, and cover the thresholds
in `crates/pp-cast/tests/dashboard.rs`.

### Low, leave unless already editing the file

`pp-routegen` RNG stays separate from the arcade RNG.

`grade_ramp` in `pp-view` profile code and `grade_rgb` answer different
questions.

`slope_at` in `pp-godot` `scenery.rs` (step 2 m, clamped) and
`terrain.rs` (step 16 m, returns a normal), and `pp-world`
`landmarks.rs` (step 6 m) are the same finite difference with
different steps. Merging them would change the ground. The unused
copy in `pp-godot` landmarks is already deleted.

Shell rows, menu lines, and together rows are three view models. One
struct would force the drawers to share columns they do not share.

## Order

1. **Done (1 Dec 2026).** Deleted the landmark box builders and
   `slope_at`. Removed `#![allow(dead_code)]`. Deleted `blend_w` and
   `blend_y`. Removed the two stale HUD allows. Hid `height_along` and
   `chain_length` behind `#[cfg(test)]`.
2. Point summary Time, distance, power, and speed at `format.rs`.
   Make `result_clock` and `segment_clock` call the same second-rounding.
3. Delete `pp-bots/src/rng.rs` and use `pp_arcade::Rng`.
4. Extract the BlueZ name, adapter, and thread helpers inside `pp-trainer`.
5. Split `together.rs` into `together/` and move its tests. Godot
   already imports and draws `Together`. The module is live code on
   both sides of the seam.
6. Move `session.rs` tests out, then move heart, course, and dashboard
   methods onto the modules that already own that state.
7. Split `game.rs` adapters and `hud.rs` paint surfaces when the HUD
   is next changed.
8. Move Strava HTML and the landmark shaders out of Rust strings.
9. Done for the index. `AGENTS.md` names `pp-net`, the session room,
   and `together.rs`. Do not delete them. They are live multiplayer code.

## Out of scope

Do not add a new crate for menus, clocks, or RNG.

Do not merge the trainer Bluetooth session with the heart-rate session.

Do not delete `pp-net`, `pp-steam`, the session room, or `Together`.
They are tested and wired. Godot draws `Together` and the session opens
rooms.