# Cleanup todo

Inspection of the crates on 28 Nov 2026. Line counts are `wc -l`.
This is a backlog. Nothing here has been deleted or split yet.

Rust has no base classes. The shared-code items below mean one type,
one trait, or one helper, in the crate that already owns the job.

## Verdict

There is dead code. It is concentrated, not spread through every crate.

The shipped ride compiles and calls the HUD, the session, and the
landmark models. The unused pieces are old box meshes, two heightfield
buffers that are filled and never read, and a few public helpers that
only tests call.

`pp-net`, `pp-view::together`, and `pp-session`'s room are the
multiplayer work, not dead code. All three are tested. `pp-session`
depends on `pp-net` and hosts or joins on the in-memory pipe. The
title screen does not open `together.rs`, and Godot does not draw it.
Nothing in the game calls `host_room` or `join_room` yet. Do not
delete them. Split `together.rs` before a Godot screen imports it.
`EndlessRoute` is still unused. Leave it.

`together.rs` is Rust only. It does not embed HTML, JavaScript, or
CSS. The mix of languages is elsewhere: GLSL string literals in the
Godot world modules, and HTML string literals in `pp-strava`.

## Dead code

Safe to remove. Each symbol was searched. The only matches are the
definition, or a test in the same file.

### `crates/pp-godot/src/world/landmarks.rs`

The file starts with `#![allow(dead_code)]` and says box stand-ins are
disabled until a CC0 model replaces them. `spawn_one` (line 288) already
calls the model builders (`build_village_models`, `build_waterfall_models`,
`build_temple_models`, `build_bridge`, `build_cacti`, and the farm
builders). The box builders have no callers.

| Symbol | Line | Replacement already in `spawn_one` |
| --- | --- | --- |
| `slope_at` | 335 | unused; scenery and terrain have their own |
| `build_waterfall` | 985 | `build_waterfall_models` |
| `build_village` | 1023 | `build_village_models` |
| `build_cross` | 1073 | none; no caller |
| `build_turbines` | 1114 | none; no caller |
| `build_lake` | 1138 | none; no caller |
| `build_pylons` | 1161 | none; no caller |
| `build_herd` | 1189 | `build_animals` |
| `build_arch` | 1212 | `build_bridge` for `"arch"` |
| `build_temple` | 1242 | `build_temple_models` |
| `build_oasis` | 1276 | none; no caller |
| `build_dish` | 1309 | none; no caller |
| `build_wreck` | 1335 | `prop` of the cart model |
| `build_cactus` | 1361 | `build_cacti` |
| `build_horn` | 1841 | `add_horizon` uses cliff models |
| `build_butte` | 1878 | `add_horizon` uses rock models |

After those functions are gone, delete `#![allow(dead_code)]` so the
next unused function fails the build. Keep `water_material`,
`smoke_material`, `blade_mesh`, `sail_mesh`, and `quad`. The live
builders still call them. The four `shader_type` strings stay until
the shader split below.

### `crates/pp-world/src/heightfield.rs`

`Field::blend_w` and `Field::blend_y` (lines 38–41) are filled in
`Field::new` (lines 91–92 and 115–118) and stored (lines 146–147).
Nothing reads `self.blend_w` or `self.blend_y`. Drop the fields and
the loops that only exist to fill them.

### `crates/pp-world/src/ground.rs`

`height_along` (line 568) and `chain_length` (line 598) are `pub` and
`#[allow(dead_code)]`. The only calls are the tests at lines 672–676.
Move them under `#[cfg(test)]`, or stop exporting them.

### Stale allows (the code is live)

| File | Symbol | Line | Caller |
| --- | --- | --- | --- |
| `crates/pp-godot/src/hud.rs` | `RideHud::present` | 267 | `game.rs` line 1361 |
| `crates/pp-godot/src/hud.rs` | `RideHud::set_pad_badge` | 372 | `game.rs` line 1367 |

The comment on `present` says `game.rs` will call it once it is wired.
It is already wired. Remove both `#[allow(dead_code)]` attributes.

`hud.rs` line 18 `#[allow(unused_imports)]` is intentional. Leave it.

`pp-rider` `#[cfg_attr(not(test), allow(dead_code))]` on pose joints is
test-only by design. Leave it.

No `todo!`, `unimplemented!`, or `FIXME` in `crates/`.

## Reserved, not dead

Do not delete these. `pp-net` and `Together` are the multiplayer
implementation, and the session already sits on the room. Endless
roads are still unused. What is still uncalled is the Godot screen
and the Steam and LAN transports.

| What | Where | What calls it today |
| --- | --- | --- |
| Whole `pp-net` crate | `crates/pp-net/` | Its own tests (`tests.rs`, 1415 lines) and `pp-session` (`Cargo.toml` depends on `pp-net`). The game binary does not open a room. |
| `trait Lobby` | `crates/pp-net/src/lobby.rs` line 130 | No `impl Lobby` in the repo. Steam and direct connect are the implementors, and neither crate exists yet. |
| Session room | `crates/pp-session/src/room.rs` | `Session::host_room`, `join_room`, and `tick`. Tests in `session.rs`. No Godot call. |
| `Together` and the ride-together strings | `crates/pp-view/src/together.rs` | Tests in that file. `lib.rs` exports the module. No Godot screen opens it. The module comment says the title screen does not open it yet. |
| `EndlessRoute` | `crates/pp-routegen/src/endless.rs` (272 lines) | `pp-routegen` tests only. `lib.rs` says `pp-course` cannot store one yet. |

`AGENTS.md` lists `pp-net`, `pp-session/src/room.rs`, and `together.rs`.
Steam, the menus, and LAN discovery are still unwired. `docs/multiplayer.md`
marks that under Order of work.

## Module layout

A short `#[cfg(test)]` module at the bottom of a file matches the rest
of this repo. The problem is a production module that is also a second
program, with the tests glued on the end.

Inline tests are fine under about 200 lines. Past that, move them to
`tests.rs` beside the module, the way `pp-rider`, `pp-bots`, `pp-net`,
and `pp-strava` already do.

### Bad

| File | Lines | Production | Tests start | What to split |
| --- | --- | --- | --- | --- |
| `crates/pp-session/src/session.rs` | 5614 | `impl Session` at 265–2562 | 2863 (~2750 lines) | See the method groups below. |
| `crates/pp-godot/src/game.rs` | 3189 | `INode3D` 113, `impl Game` 452 and 1281 | none | Free functions at 2744–3189 are view adapters. |
| `crates/pp-godot/src/hud.rs` | 2241 | HUD, console board, elevation strip, ride chrome | none | One file per painted surface. |
| `crates/pp-view/src/together.rs` | 2294 | types, state machine, rows, address editor, ride chrome | 1346 (~949 lines) | Directory `together/`. |
| `crates/pp-godot/src/world/landmarks.rs` | 1975 | model spawn plus dead box meshes plus four GLSL shaders | none | Delete the dead builders. Move shaders out. |

`session.rs` methods, grouped by the job they already do. The private
half from `apply_sim_power` (1532) through `reap_drops` (2552) is link
observation, the physics step, the dashboard thread, and deferred drops.

| Group | Methods | Home that already exists, or a new file under `session/` |
| --- | --- | --- |
| Tick | `tick`, `tick_ready`, `send_grade`, `apply_sim_power` | Keep on `Session`. This is the frame API. |
| Trainer link | `start_scan`, `discovered`, `connect`, `disconnect`, `auto_connect`, `pairing`, `search_again`, `observe_link`, `poll_auto`, `note_link_events`, `connection` | `pp-session` already has `link.rs` and `connection.rs`. The scan and connect methods can move behind those. |
| Heart rate | `set_heart_rate_factory`, `heart_rate_entries`, `connect_heart_rate`, `forget_heart_rate`, `heart_rate_state`, `heart_rate_name`, `open_heart`, `disconnect_heart`, `note_heart_events`, `with_strap_heart` | `heart.rs` already owns the strap. These are pass-throughs on `Session`. |
| Course pick | `course`, `set_course`, `course_catalog`, `register_routes`, `reroll`, `set_course_reversed`, `reload_course_direction`, `commit_course`, `active_course_label`, `active_course_label_with_direction`, `active_theme_name`, `active_mood_name`, `active_is_solitary` | `course_sel.rs` already owns the catalog. |
| Keyboard rider | `nudge_sim_power`, `set_sim_power`, `sim_power_w`, `virtual_gear`, `shift_virtual_gear` | Stay small, or sit next to `pp-view` power only as a session store. The watts stay on `Session`. |
| Arcade, workouts, Strava | `play`, `profile`, `set_lane_position`, `activate_powerup`, `workouts`, `select_workout`, `set_workout_bias`, `skip_workout_step`, `accept_ramp_ftp`, `begin_strava_connect`, `upload_last_ride_to_strava`, and the other Strava methods at 1372–1403 | `play.rs` and `group.rs` already own the state. `Session` should keep a thin forwarder. |
| Dashboard | `push_dashboard_course` and the thread helpers from `lock_dash` (2687) | A `dash.rs` next to the cast types. The frame still must not wait on the thread. |
| Summary and files | `summary`, `end_ride`, `ride_ended`, `rides_dir`, `last_saved_ride`, `save_settings` | `stats.rs` and `settings.rs`. |
| Tests | the module at 2863 | `session/tests.rs` or `crates/pp-session/tests/`. |

`together.rs` methods:

| Lines | Methods | Proposed file |
| --- | --- | --- |
| 29–339 | `NetCaps`, `Page`, `Mode`, `LobbyModel`, `TogetherView`, `NearbyInput`, `NetNotice` | `together/types.rs` |
| 351–845 | `Together::new`, `set_friends`, `set_rides`, `set_lobby`, `handle`, `view`, `hub_activate`, `lobby_activate`, `address_command`, `address_up`, `address_down` | `together/machine.rs` |
| 855–971 | `nearby`, `riders_chip`, `toast`, `result_line`, `dropout_line`, `result_clock`, `align_distance` | `together/ride_chrome.rs` |
| 997–1265 | `hub_rows`, `lobby_rows`, `lobby_row`, `names_to_rows`, `ride_rows`, `move_selection` | `together/rows.rs` |
| 1267–1344 | `valid_address`, `valid_port`, `valid_ipv4`, `valid_octet`, `cycle_symbol`, `pop_char`, `replace_char` | `together/address.rs` |
| 1346–2294 | `hub_rows_follow_caps`, `address_d_pad_edits_the_line`, `result_line_formats_finishers_and_dropouts`, `nearby_wraps_a_full_lap_back_beside_the_rider`, and the other 17 tests | `together/tests.rs` |

`game.rs` free functions that build view data, from line 2744:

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

| File | Lines | Note |
| --- | --- | --- |
| `crates/pp-trainer/src/session.rs` | 3203 | FTMS session state machine. Tests from line 1714. Different type from `pp_session::Session`. The shared name is the layout bug. |
| `crates/pp-trainer/src/ble.rs` | 1224 | BlueZ trainer session. Expected size. Share helpers with `heart_ble.rs` (below). |
| `crates/pp-course/src/course.rs` | 1970 | Parse, builtins, and `include_str!` of route JSON. Tests from line 1072. |
| `crates/pp-session/src/settings.rs` | 1525 | Schema plus load and save. Tests are about 470 lines. |
| `crates/pp-session/src/play.rs` | 1394 | Segments, ghost, fish, badges. Documented owner. Tests are about half the file. |
| `crates/pp-arcade/src/profile.rs` | 1448 | Badge profile and TOML. Tests from the last third. |
| `crates/pp-arcade/src/fish.rs` | 1197 | Fish field. Tests are about 540 lines. |
| `crates/pp-view/src/shell.rs` | 1173 | Title, pause, summary, course list. Tests from line 786. |
| `crates/pp-view/src/sound.rs` | 1123 | Mix, cue, director, and demo in one file. |
| `crates/pp-view/src/music.rs` | 1087 | Director, folder scan, and manifest JSON. |
| `crates/pp-view/src/menu.rs` | 1062 | Settings state machine and row text. `pairing_command` and `heart_command` are the same list walk. |
| `crates/pp-godot/src/screens.rs` | 1049 | Shell overlay plus `RouteMap` (from line 798). |
| `crates/pp-record/src/fit.rs` | 1042 | FIT encoder and the file write. |
| `crates/pp-record/src/recorder.rs` | 1011 | Sample timing and the summary. |
| `crates/pp-strava/src/lib.rs` | 1047 | Link, OAuth poll, background thread. |
| `crates/pp-segments/src/segment.rs` | 1013 | Detection plus a long inline test module. |
| `crates/pp-ftms/src/fec.rs` | 1024 | One protocol. Fine until a second feature lands in the same file. |
| `crates/pp-net/src/room.rs` | 1331 | `HostRoom` and `ClientRoom` together. Tests already live in `tests.rs` (1415 lines). `pp-session` calls this. Leave the file whole. |
| `crates/pp-world/src/planner.rs` | 1114 | Chunk planner. One job. |

`pp-view` `shell.rs`, `menu.rs`, `music.rs`, and `sound.rs` should follow
the `together/` split if they are opened for a feature: state machine,
row text, and `tests.rs`.

### Languages in the wrong file

| File | What is embedded | Better home |
| --- | --- | --- |
| `crates/pp-godot/src/world/landmarks.rs` | `WATER_SHADER`, `BLADE_SHADER`, `SMOKE_SHADER`, `SAIL_SHADER` | `godot/assets` shader files, loaded the way models already are, or `include_str!` of a `.gdshader` next to the module. |
| `crates/pp-godot/src/world/terrain.rs`, `scenery.rs`, `atmosphere.rs`, `road.rs` | GLSL in `r#"..."#` | Same treatment, one shader per file, when that module is next edited. |
| `crates/pp-strava/src/pages.rs` | Six HTML documents as Rust strings (156 lines) | `pages/*.html` plus `include_str!`, matching `pp-cast`. |
| `crates/pp-cast/src/dashboard.html` | 1309 lines of HTML and JavaScript | Already the right shape. `http.rs` includes it. Leave it. |
| `crates/pp-workout/src/zwo.rs` tests | Workout XML fixtures | Fine inside tests. Production `.zwo` files already live on disk. |

`together.rs` is not on this list.

### Already a good layout

Leave these alone.

`pp-core`, `pp-controllers`, `pp-cast`, `pp-routegen` (apart from
`EndlessRoute` waiting on `pp-course`), `pp-world` (apart from the dead
heightfield fields), `pp-bots`, `pp-rider` (production is split;
`tests.rs` is 1599 lines and that is the right place for it).

`pp-view/src/lib.rs` is a flat module list. `hud.rs` (143), `arcade.rs`
(110), `hold.rs` (53), `format.rs`, `prompts.rs`, `extras.rs`,
`controllers.rs`, `power.rs`, and `scatter.rs` are one job each.

Small `pp-session` files are already the right cut: `link.rs`,
`connection.rs`, `heart.rs`, `readout.rs`, `stats.rs`, `events.rs`,
`zones.rs`, `signal.rs`, `trace.rs`.

## Shared code

Each row is the same logic pasted, or two types that will drift when
multiplayer is wired. Severity is how wrong a ride can look or save
if one copy changes.

### High

**Clock policy is three copies.** `docs/ui.md` says a ride time is
`h:mm:ss` with the hour always present. `format_clock` in
`crates/pp-view/src/format.rs` (line 77) is documented as the summary
clock and prints total minutes (`m:ss`). `summary_figures` in
`game.rs` (line 2794) calls `format_clock` for the Time figure.
`result_clock` in `together.rs` (line 949) switches to `h:mm:ss` at
60 minutes, which matches the results paragraph in `docs/ui.md`.
`segment_clock` in `arcade.rs` (line 15) is another `m:ss`, capped at
24 hours by `sane_seconds` (line 77). `format_elapsed` caps at a year.

Home: `format.rs`. One `whole_seconds`. `format_elapsed` for ride time.
`result_clock` and `segment_clock` call it. Then point `summary_figures`
at `format_elapsed`, and make the `format_clock` comment match `ui.md`.

**Summary figures skip the format helpers.** `summary_figures`
(lines 2780–2810) builds distance, climbing, power, and speed with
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
`valid_ipv4`, `valid_port`, lines 1267–1313) live only on the view
side. When a screen opens `Together`, the view types should be a
display of the `pp-net` types, not a second definition.

### Medium

**Settings menu walks two lists the same way.** `pairing_command`
(`menu.rs` line 312) and `heart_command` (line 347) both clamp the
index, treat the last row as disconnect or forget, and return to the
main page on Back. One private list helper on `MenuState`.

**Shell, menu, and together each move a cursor.** `shell.rs`
`move_focus` (about line 765) wraps. `together.rs` `move_selection`
(line 1250) does not wrap. The menu clamps inline. The product rules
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
`pp-session/src/settings.rs` (812), `pp-segments/src/records.rs` (311),
`pp-arcade/src/profile.rs` (860), and `pp-strava/src/store.rs` (160).
The Strava one uses the process id only. The other three add a
timestamp. `quarantine` in `records.rs` (297) and `profile.rs` (844)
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

`slope_at` in `pp-godot` `scenery.rs` (step 2 m, clamped), `terrain.rs`
(step 16 m, returns a normal), and `pp-world` `landmarks.rs` (step 6 m)
are the same finite difference with different steps. Merging them would
change the ground. Delete only the unused copy in `pp-godot` landmarks.

Shell rows, menu lines, and together rows are three view models. One
struct would force the drawers to share columns they do not share.

## Order

1. Delete the landmark box builders and `slope_at` in that file. Remove
   `#![allow(dead_code)]`. Delete `blend_w` and `blend_y`. Remove the
   two stale HUD allows. Hide `height_along` and `chain_length` from
   the public API.
2. Point summary Time, distance, power, and speed at `format.rs`.
   Make `result_clock` and `segment_clock` call the same second-rounding.
3. Delete `pp-bots/src/rng.rs` and use `pp_arcade::Rng`.
4. Extract the BlueZ name, adapter, and thread helpers inside `pp-trainer`.
5. Split `together.rs` into `together/` and move its tests. Do this
   before a Godot screen imports it. The module is live code. The
   session seam has landed and does not draw it.
6. Move `session.rs` tests out, then move heart, course, and dashboard
   methods onto the modules that already own that state.
7. Split `game.rs` adapters and `hud.rs` paint surfaces when the HUD
   is next changed.
8. Move Strava HTML and the landmark shaders out of Rust strings.
9. Done for the index. `AGENTS.md` names `pp-net`, the session room,
   and `together.rs`. Do not delete `pp-net` or `Together`. The game
   still does not open a room.

## Out of scope

Do not add a new crate for menus, clocks, or RNG.

Do not merge the trainer Bluetooth session with the heart-rate session.

Do not delete `pp-net`, the session room, or `Together`. They are
tested. Godot still does not draw `Together`, and the game does not
call `host_room`. Do not delete `EndlessRoute`. The game binary does
not reference it, and `pp-course` cannot store one yet.
