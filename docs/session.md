# Ride session

`pp-session` is the Godot-free ride. It owns the Penguin Pass [`Ride`](../crates/pp-course/src/ride.rs), the active trainer, a copy of the user settings, and the optional companion dashboard. The frame loop calls `Session::tick` and reads plain data back. It does not link Godot.

## What a tick does

Once per frame, with `dt_s` in seconds:

1. Read the active trainer. A Bluetooth trainer with no fresh sample, or a link that is not connected, is 0 W. The previous wattage is not kept.
2. Step the ride. A zero, negative, or non-finite `dt_s` does not move the bike.
3. If that trainer is connected and `control_trainer` is true, send `road_grade * trainer_difficulty`. The trainer crate already coalesces grades, so the session sends every frame and does not add a second limiter. A send error does not fail the frame. When `control_trainer` is false, the tick sends no command. On that same tick the session sends road feel for a controlled connected trainer. The surface comes from [`Course::surface_over_travel`](../crates/pp-course/src/course.rs) on the lap-distance interval since the last send (so a long hitch cannot skip a short deck), then `surface_under` leaves paved roads smooth when the course has no span. Penguin Pass sends wooden boards from 120 m to 131.6 m on the valley creek bridge. On a trail, each lane rides the bed span under the wheel (`gravel` or `off-road`).
4. Publish telemetry when the dashboard is already listening. A dashboard that is still starting is skipped.
5. Return the telemetry.

The simulated rider is a `SimTrainer`. `nudge_sim_power` steps by 25 W and `set_sim_power` sets a target, both clamped to 0..=1500 W. Cadence is 0 rpm at 0 W and 85 rpm otherwise. Those calls do nothing while a real trainer is the active source, including while its link is down.

## A shared ride

A session with no room is a solo ride. `tick` still returns immediately. When a room is open, the tick polls it first and passes `dt_s` through. The room caps a long frame. That call does not sleep. After the ride has ended, the tick stops polling. `leave_room` still works.

Each joined tick sends this rider's distance, speed, power, cadence, and lane. Heart rate goes out only when `share_heart` is true. While the phase is `Ready`, that sample's distance stays 0. The host also sends its pace riders after the local peloton moves. A client does not run its own peloton and does not list those local bots: it draws the humans and bots the room has smoothed. Remote distances are shifted by whole laps onto this rider's odometer. Draft is the smaller of the local peloton and any remote rider, and `draft_saving_pct` uses that combined factor.

`start_together` is the host's start. The room names a clock time. When the room leaves gathering, `tick` calls `begin_ride`. Leaving the room, losing the host, or being refused does not stop the trainer or the FIT recorder. The bike keeps the course it already had.

Penguin Pass and Lonely Road are sent as the embedded route JSON. Custom routes send the stored JSON text. Generated routes send the stable route JSON and fingerprint; a guest rebuilds locally when the fingerprint matches. A guest who cannot build the course is refused and keeps their saved course choice after they leave.

`Session::set_lobby` wires a [`pp_net::Lobby`] backend. `together_host`, `together_join`, `together_leave`, `together_refresh_list`, `together_invite`, `together_set_visibility`, `together_set_rules`, `together_kick`, and `start_together` are the menu entry points. `together()` is the read model for riders, rules, countdown, and `TogetherResult` rows. `host_fake_riders` opens a memory-pipe room with scripted guests. `LobbyFailed`, `RoomCourseInstalled`, `RaceFinished`, and `RiderFinished` are ride events.

While a guest is in a room, the host’s course, sky, fish, powerups, and bot count apply for the ride. `effective_time_of_day`, `effective_weather`, `effective_fish`, `effective_powerups`, and `effective_arcade` expose the values rendering and physics should use without writing the settings file. When a guest leaves through `leave_room`, `together_leave`, or `end_ride`, the session restores the guest’s saved course, direction, time of day, weather, arcade flag, and bot count and queues `RoomCourseInstalled` for the solo course. `leave_room_internal` clears `room_sky`, so after restore `present` reads the guest sky and weather through `effective_time_of_day` and `effective_weather`. Godot drains that event on the same frame as leave and swaps the 3D world through the same async closed-course load as a title pick. Reconnect and room-handshake paths that call `leave_room_internal(false)` keep the host course until the guest fully leaves.

Opening `host_room` or `join_room` while already riding finishes the current activity and writes the FIT file when the ride is long enough, then holds the bike on the line. `end_ride` on a guest sends bye so the host roster drops them immediately. `end_ride` on the host closes the room for everyone. `restart` leaves any open room.

In a race (`RideMode::Race`, `laps >= 1`), each session sends one `Finish` when its distance reaches the lap distance times the lap count, measured from the room clock at the shared start. The bike keeps rolling after that. `together().results` stays current. A group ride never sends a finish.

`display_name` is the name other riders see. A missing or blank name is stored as empty, and the room shows `Rider`. `share_heart` defaults to false. The event queue reports a rider joining, leaving, or dropping out, the countdown, riding solo, a refused room, a lost host, and a completed join.

## Trainer difficulty

`trainer_difficulty` is the fraction of the real road grade sent to the trainer, from 0.0 to 1.0. The default is 0.5.

For [Google Cast](google-cast.md#matching-hills-to-the-tv), `cast_delay_s`
can offset the grade sent to the trainer. `Session::send_grade` keeps a
bounded history of raw grades by ride time and applies the current difficulty
to the most recent sample at least that old. It sends flat grade while
waiting for playback or history. A stall, delay change, course change,
restart or loss of trainer control discards old grades. Power, physics,
recording, road feel and ERG remain live. Ending a ride still sends flat
grade immediately.

On-screen speed always uses the real grade. Difficulty only scales what the legs feel. `0.0` holds the trainer flat. `1.0` sends the road grade unchanged. It does not change telemetry, the course, or the physics.

## Connect, disconnect, reconnect

The session starts on the simulated rider and does not open Bluetooth until `start_scan`, `connect`, or `auto_connect`. Those calls join the process-wide BLE scanner when a real radio is needed.

`start_scan` builds the trainer through the factory. The real factory is `BleTrainer::spawn_with`, which reads the shared advertisement table rather than starting its own discovery. `control_trainer` true uses control mode. `control_trainer` false uses read-only mode: the game reads power, cadence, and heart rate, and it does not take control or send grade. The trainer stays in whatever mode the rider set on it. If Bluetooth cannot start, the status line is `Bluetooth unavailable: ...` and the ride continues.

Turning `control_trainer` off or on while a trainer is open drops that connection on a background thread and opens a new one in the new mode. If a link was requested, the session connects to the same id again. Until that link is up the keyboard rider stays out, and the status line says `reconnecting`.

The spawn copies `rider_mass_kg`, `bike_mass_kg`, and `wheel_circumference_m` into the trainer config. Tacx FE-C uses the rider weight (page 55) so a slope feels like the rider's weight. CSC wheel speed and trainer distance use `wheel_circumference_m`. Changing either mass in settings updates the on-screen physics immediately. When a controlled trainer is already connected, [`Session::apply_settings`] also queues a mass update on the link: FE-C resends page 55, Wahoo resends simulation parameters, and Zwift resends the physical command. FTMS indoor-bike simulation has no live rider-mass field, so physics still updates on the next tick but the trainer grade model does not get a new weight over FTMS. Read-only mode never writes masses to the trainer. A change to `wheel_circumference_m` updates the open link immediately when the trainer is connected; it does not change HUD kilometres or FIT distance.

`connect` queues a connection. The trainer becomes the active source only once its state is connected, and `last_trainer_id` is updated then. When that id changes and a settings path is known, the session writes the settings file so the remembered trainer survives the next launch.

If a connected trainer later reports disconnected or failed, the session keeps the trainer object. The trainer reconnects on its own with backoff. Power is 0 W until samples resume. The simulated rider is not swapped in: a rider who stops pedaling is not pushed by the keyboard target.

`disconnect` returns to the simulated rider. Dropping a `BleTrainer` can block for about three seconds while the radio thread exits, so the session moves that value onto a short-lived `pp-session-drop` thread and returns immediately. The thread exits when the drop finishes. Dropping the `Session` joins any helper still running, which is for shutdown, not for a frame. The remembered trainer id is left in place.

`auto_connect` starts the trainer link and keeps each `tick` in `poll_auto` until `last_trainer_id` shows up in `discovered()`, the same shared advertisement list the Bluetooth trainer reads from the process scanner. Matching is the saved device key (MAC on Linux and Windows, platform PeripheralId when the OS hides the MAC) or a case-insensitive name fragment, then `connect` runs. It does nothing when the id is missing. Discovery keeps running after that wait; a trainer that appears later still connects.

Title **Start** and **Ride again** wait while that remembered trainer is still being sought. After [`REMEMBERED_TRAINER_WAIT_S`](../crates/pp-session/src/session.rs) (10 s) with no connected trainer, [`Session::remembered_trainer_needs_pairing`] is true. Godot then leaves the title wait and opens pairing so the rider can retry or pick another trainer. Keyboard power stays a testing path. `last_trainer_id` stays. `--fake-trainer` and `--no-bluetooth` skip this wait.

Status lines the HUD can show:

- `Simulated rider`
- `Scanning for trainers`
- `Connecting to Tacx Neo 2T`
- `Tacx Neo 2T: connected, resistance follows the road`
- `Tacx Neo 2T: connected, reading only`
- `Tacx Neo 2T: reconnecting, reading only`
- `Tacx Neo 2T: connection lost, retrying`
- `Bluetooth unavailable: ...`

A trainer warning is appended in parentheses, for example `Tacx Neo 2T: connected, resistance follows the road (control not permitted)`.

`status().dashboard` is `Off`, `Starting`, `Running`, or `Failed`. URLs are present only while `Running`. `dashboard_error` is set only when `Failed`. Starting the dashboard, and rebinding it when the port changes, returns immediately. The bind runs on a `pp-session-dash` thread. Telemetry published while that thread is still starting is not sent. Dropping the session joins the thread.

## Rider weight during a ride

`apply_settings` calls `Ride::set_rider`. Mass, bike mass, and FTP take effect on the next tick. Speed, distance, lap, and elapsed time stay where they are. `rider()` and `settings().rider_profile()` match after `apply_settings`. When masses change and a controlled trainer is connected, the session calls [`Trainer::set_masses`] on that link without reconnecting. `restart()` still returns the bike to the start line and keeps the current profile. CdA and Crr stay at the `RiderProfile` defaults. Difficulty still applies on the next tick and does not change on-screen speed.

The settings mockup `settings-weight-note.png` says a weight change waits for restart. That note is outdated. Rider, bike, and FTP changes are live on the next tick.

## Settings file

TOML. Unknown keys are ignored. Missing keys use defaults, so an older file still loads. A missing file is the defaults and is not created until a save. An unreadable or malformed file loads as defaults, returns a warning, and is not overwritten. Out-of-range numbers are clamped to the nearest bound. NaN is replaced with the field default. `+infinity` uses the upper bound and `-infinity` the lower bound. Those corrections are named in the warning and are written back only on the next save.

Save writes a temporary file in the same directory and renames it over the destination. The parent directory is created if needed.

```toml
# Penguin Pass settings
#
# Masses are kilograms. ftp_w is watts. trainer_difficulty is the fraction
# of the real road grade sent to the trainer (0.0 to 1.0). On-screen speed
# always uses the real grade. This only scales what the legs feel.

rider_mass_kg = 75.0
bike_mass_kg = 9.0
wheel_circumference_m = 2.105
ftp_w = 200
trainer_difficulty = 0.5
last_trainer_id = "AA:BB:CC:DD:EE:FF"
dashboard_enabled = true
dashboard_port = 7878
fullscreen = true
control_trainer = true
music_volume = 60
music_folder = "/home/rider/Music/rides"
```

| Field | Default | Valid |
| --- | --- | --- |
| `rider_mass_kg` | 75 | 30 to 200 kg |
| `bike_mass_kg` | 9 | 4 to 30 kg |
| `wheel_circumference_m` | 2.105 | 1.5 to 2.6 m; CSC trainer speed and distance |
| `ftp_w` | 200 | 50 to 600 W |
| `trainer_difficulty` | 0.5 | 0.0 to 1.0 |
| `cast_delay_s` | 0.0 (off) | 0.0 to 12.0 seconds, Google Cast only |
| `last_trainer_id` | absent | trainer device key or name |
| `dashboard_enabled` | true | true or false |
| `dashboard_port` | 7878 | 1024 to 65535 |
| `fullscreen` | true | true or false |
| `view_distance_m` | 1024 | 512 to 2560 m, step 128 |
| `taa` | false | true or false; Forward+ only |
| `msaa` | 2 | 0 (off), 2, 4, or 8 |
| `scale_3d` | `native` | `native`, `ultra_quality`, `quality`, `balanced`, or `performance` |
| `control_trainer` | true | true sends grade; false only reads |
| `course` | `penguin_pass` | a JSON route id (`penguin_pass`, `lonely_road`, `millbrook_crossing`, `redrock_caldera`, `welcome_to_the_jungle`, or another folder id), or `{ terrain, distance_km, seed }` |
| `music_volume` | 60 | 0 to 100 |
| `music_folder` | absent | path to the rider's music folder |
| `rider` | `nils` | preset id from [`RiderPreset::all()`](../crates/pp-rider/src/build.rs); unknown text is kept |
| `kit` | `default` | `default` or a kit id such as `kit-sunrise`; blank loads as `default` |
| `bike` | `all-rounder` | cosmetic frame id: `all-rounder`, `aero`, `gravel`, `classic-steel`, or `tt`; unknown text is kept and falls back to All-Rounder at load when blank |
| `bot_riders` | `classic` | `classic` (Tier-1 human bots only) or `all` (mix in Penguin, Goblin, Orc, Yeti, Cyber-Rider on the peloton) |
| `bot_power_pct` | 50 | 1 to 100. Trims the pack power scale from your FTP and rider mass; 100 matches the cast to your FTP at 200 W and 75 kg |
| `zwift_controllers` | false | true or false |
| `openbikecontrol` | false | true or false |
| `heart_rate_id` | absent | device key of a heart-rate strap |
| `heart_rate_name` | absent | advertised name of that strap |
| `display_name` | empty | any text; blank or missing stays empty |
| `share_heart` | false | true sends heart rate to other riders |
| `resting_hr_bpm` | absent | 30 to 110; optional heart-zone anchor |
| `max_hr_bpm` | absent | 120 to 230; optional heart-zone anchor |
| `lthr_bpm` | absent | 100 to 215; optional lactate-threshold HR for Z4/Z5 splits |
| `announcer` | `male` | `off`, `male`, `male_reduced`, `female`, or `female_reduced`. Male is Puck. Female is Zephyr. Reduced keeps that voice and speaks less often. Blank or unknown loads as `male`. |
| `announcer_volume` | 95 | 0 to 100. Coach voice level. Missing loads as 95. |

Older settings files may still use `tv_dashboard_enabled` or
`tv_dashboard_port`; those legacy keys are accepted on load.

`fullscreen` is stored here. Godot applies it to the window. The session does not.

`taa` and `msaa` are stored here. Godot applies them to the ride viewport and the Cast `SubViewport`. The session does not. An older file without `taa` loads false. A saved `taa = true` stays on until the rider turns it off. An older file without `msaa`, or a value that is not 0, 2, 4, or 8, loads 2. TAA is Forward+ only; the Mobile renderer ignores it. MSAA still applies on Mobile.

`scale_3d` is stored here. Godot applies it to the ride viewport, the shot `SubViewport`, and the Cast `SubViewport`. The session does not. An older file without `scale_3d`, or an unknown value, loads `native`. Native is bilinear at scale 1.0 so the TAA setting still works. Other presets undersample the 3D buffer: Ultra Quality 0.77, Quality 0.67, Balanced 0.59, Performance 0.5. Forward+ uses FSR 2.2 at that scale. Mobile uses bilinear at that scale. The HUD stays native.

`view_distance_m` is how far terrain stays loaded around the rider, in metres. An older file without the key loads 1024. Out-of-range values clamp, then snap to the nearest 128 m step. The menu edits it; closed and endless chunk streaming pick up the new value on the next ride tick.

`course` is the route loaded at the next start. JSON routes, including the shipped built-in ids, load as `CourseChoice::Custom` (`json_route(id)`). Settings strings stay `penguin_pass`, `lonely_road`, `millbrook_crossing`, `redrock_caldera`, and `welcome_to_the_jungle`. `terrain` is `flat`, `rolling`, `mountain`, or `desert`. An older file with no `course` key loads Penguin Pass. A saved course that cannot be generated also loads Penguin Pass, and the session queues `CourseUnavailable` instead of crashing.

`music_volume` is the playback level Godot applies, from 0 to 100. `music_folder` is the rider's own folder of music files. An older file without these keys loads volume 60 and no folder. A folder that is not on disk is kept. `Settings::missing_music_folder` returns that path so the menu can say it is missing.

`rider` is the on-screen rider preset. A missing key loads `nils`. Any other text is kept. `kit` is the jersey paint; missing or blank loads `default`. `bike` is the cosmetic frame; missing or blank loads `all-rounder`. `bot_riders` loads `classic` when missing; only `all` (any casing) selects the expanded bot cast—anything else normalizes to `classic`. `zwift_controllers` and `openbikecontrol` load `false` when the key is missing. `heart_rate_id` and `heart_rate_name` remember a strap. Delete them, or call `forget_heart_rate`, to forget it. An older file without these keys loads `nils`, `default` kit, `all-rounder` bike, `classic` bot riders, controllers off, and no strap.

`display_name` is the name other riders see. A missing or blank value loads as empty. The settings file does not invent a name. Settings → **Connections** → **Display name** edits the same field with the D-pad; blank still appears as `Rider` to other riders. `share_heart` loads `false` when the key is missing. When it is true, the room sample includes heart rate.

## Saved rides

Ending a tracked ride writes one FIT file, marked cycling / virtual activity, with a fake GPS map of the course from path position, plus altitude and ascent. A ride under 60 seconds or under 100 meters is not written. Virtual / untracked activities (sim rider, non-real trainer source, mixed source, or mid-ride `disconnect()` to keyboard) skip the file unless `--track-simulated` opted in. `end_ride` finishes the file when tracking applies. `restart` and `set_course` during a ride finish the current file and start another. Quitting mid-ride writes on drop when tracking applies. The title screen (`Ready`) records nothing; `hold_at_start` drops the open recording without writing it.

`RideSaved` carries the path. `RideNotSaved` carries one sentence, such as `Not saved: virtual trainer`, `Ride too short to save`, or `Could not save the ride: ...`. `last_saved_ride` is the last path this session wrote.

Files go in `rides_folder` when that settings key is set. Otherwise they go in a `rides` directory next to the settings file passed to `set_settings_path`. `set_rides_dir` replaces both, which is how tests choose a temporary directory. With none of those set, nothing is written. The directory is created on the first save. For a normal `./x play` the settings file is `user://settings.toml`, so once the game passes that path the files land in `/home/deck/.local/share/godot/app_userdata/Penguin Pass/rides`.

The ride trace is a separate CSV and is not this file. The file name uses local time. Call `set_utc_offset_minutes` with the system's offset before the ride starts. The timestamps inside the FIT file stay UTC.

## Ride trace

Set `PENGUIN_PASS_TRACE_DIR` to a directory before the session is built, or call `Session::set_trace_dir` with that directory. `./x play --trace` creates `target/traces/<stamp>/` and exports the variable. Unset or empty means no file and no work on a tick. The variable is read once, when the session is constructed.

The file is `<dir>/ride.csv`. The directory is created if it is missing. On open the session prints `pp-session: trace <absolute path>` to stderr. If the file cannot be opened it prints `pp-session: trace not opened <path>: <reason>` and the ride continues.

One row per tick in `ready` and `riding`. Rows stop after `end_ride`. The writer is buffered, flushed at least once a second, and flushed again on `end_ride` and when the session is dropped. pp-trainer may later write `<dir>/ble.csv` beside this file. `unix_ms` is the wall clock in both, so the rows can be joined.

| Column | Meaning |
| --- | --- |
| `unix_ms` | Wall clock, milliseconds since the Unix epoch, read once per tick |
| `clock_s` | Session clock after the tick, seconds |
| `dt_s` | Frame duration the tick accepted, seconds |
| `phase` | `ready` or `riding` |
| `source` | `sim`, `trainer`, or `none` |
| `link` | `idle`, `scanning`, `connecting`, `connected`, `disconnected`, or `failed` |
| `power_w` | Watts this tick fed to the physics and the summary. Empty when the source did not report power |
| `cadence_rpm` | Cadence this tick fed onward. Empty when it was not reported |
| `trainer_speed_kph` | Wheel speed on the trainer sample. Empty when the sample has none |
| `trainer_distance_m` | Wheel distance on the trainer sample. Empty when the sample has none |
| `heart_rate_bpm` | Heart rate this tick fed onward. Empty when it was not reported |
| `sample_changed` | `1` when this tick's sample differs from the previous tick, otherwise `0` |
| `sample_age_ms` | Milliseconds since this tick's sample was first observed on the session clock. `0` when `sample_changed` is `1`. Empty when no sample field was reported |
| `game_speed_kph` | Speed from the bike model |
| `game_accel_mps2` | Change in game speed over the tick, divided by `dt_s`. Empty when `dt_s` is 0 |
| `grade_pct` | Course grade under the rider |
| `grade_sent_pct` | Grade most recently commanded to the trainer. Empty until one is sent |
| `distance_m` | Distance ridden |
| `power_3s_w` | Three-second mean power. Empty when the window has no sample |

`trainer_speed_kph` and `game_speed_kph` are diagnostic pairs for hardware
checks; they are not required to match. `trainer_distance_m` is the trainer
wheel odometer beside game `distance_m`. HUD speed, ride distance, and FIT
distance still use the game values. See
[speed-and-distance.md](speed-and-distance.md).

Seconds and speeds use three decimal places. Watts use one. An empty cell means the value does not exist. The file never writes `NaN` or `None`.

## Where Godot stores the file

The session takes a path. It does not choose one. Godot should pass the absolute path of `user://penguin-pass.toml` (`ProjectSettings.globalize_path`). That directory is the project user data folder, which on a desktop Linux build is under the app's Godot user data (`user://`), typically `~/.local/share/godot/app_userdata/<project name>/penguin-pass.toml`. Load it when the game starts. Save it when the rider leaves the settings screen or after a trainer connects, not every frame. Call `note_settings_load` with the load result so a damaged file can toast, and `save_settings` so a successful save can toast.

## For the interface

The HUD refreshes numbers a few times a second. `tick` still runs every frame. These calls are what the screens read.

**HUD numbers.** `readout`. Power and cadence are `None` (an em dash) when a real trainer is the source and the link is down or the sample is stale. The physics still uses 0 W, which is what `telemetry` shows. Coasting is `Some(0)`. Heart rate is `None` when no strap is reporting. The hero power is `power_3s_w`, the mean of known power over the last 3 seconds of session time. Unknown gaps are left out of that mean and still push older samples off the window, so a gap longer than 3 seconds clears it. `power_zone(power, ftp)` is the ladder: Z1 Recovery through Z7 Sprint. An exact percent boundary stays in the lower zone (55 % of FTP is Z1). At 0 W the HUD hides the ladder itself; the function still returns Z1.

**Ride list.** `telemetry` for time, distance, elevation, and the current lap. `distance_left_m` for `LEFT` on a route. This session's course is a loop, so that distance is the rest of the current lap.

**Next kilometre and skyline.** `fill_ahead(1000.0, step_m, &mut buffer)` for the road ahead. It wraps at the lap and reuses the buffer. `course().profile(step_m)` is the whole lap for the skyline. `course_facts` is the name, length, total ascent, and the steepest grades.

**Connection chip.** `connection`, not the status line. `phase` is idle, searching, connecting, connected, reconnecting, or failed. `resistance` is `Controlled` or `ReadingOnly`. Reading only covers the settings toggle. When the trainer itself refuses control, `resistance` is still `ReadingOnly` and the status line says the trainer reports power only and cannot change resistance. `plain_failure` turns the trainer's `control not permitted` text into that same sentence. `bluetooth_available` is false when the adapter cannot start. `failure_reason` is one sentence when the link failed; `failure_detail` is the raw text for the log.

**Dashboard.** `status().dashboard`, `dashboard_urls`, and `dashboard_error`. Settings uses these for the companion toggle and QR. Each publish also sends `CastServer::publish_status` with FTP, the link phase, the resistance mode, the 3-second power, and live ride energy in kcal. `take_dashboard_commands` drains companion ride-control actions queued by `POST /api/control` on the running server; the frame loop applies lane and powerup the same way as keyboard and pad input.

**Heart-rate strap.** The strap link is separate from the trainer. Nothing is spawned until `set_heart_rate_factory`. Pass `BleHeartRateFactory` for a real strap, a factory that returns `SimHeartRate` for the fake mode, and leave it unset when Bluetooth is off. `--no-bluetooth` calls `set_heart_radio_enabled(false)` so no strap link opens and Settings shows **Bluetooth unavailable** instead of **Scanning**. `--fake-trainer` keeps heart radio enabled so the simulated strap factory can run. `heart_rate_menu_line` is the Settings, Title, and Pause label; it follows the same rule as the trainer row and never claims a scan when heart radio is off. Strap `discovered()` and `heart_rate_entries` read the same shared advertisement table as the trainer list, not a second scan. A remembered `heart_rate_id` or `heart_rate_name` does not call `connect` until that strap appears in that list; each `tick` runs `poll_heart_auto`, the same wait-and-connect pass as trainer `poll_auto`, matching device key or saved name. When the name still matches but the device key changed, settings store the new key before connect. Nearby straps that are not remembered are listed only. `heart_rate_entries` is that list, strongest first, with the same signal bars as the trainer list. `connect_heart_rate` remembers the chosen strap and connects when it is already visible. `retry_heart_rate` calls `HeartRateLink::rescan` on the existing link when the strap is not connected, asks the shared scanner to keep discovering, restores auto-connect from the remembered id, and does not drop the heart GATT session or touch the trainer; it calls `open_heart` only when no link exists yet. `forget_heart_rate` clears the two settings fields and disconnects. `heart_rate_state` is the trainer crate's `ConnectionState`. `heart_rate_name` is the live name, or the remembered name when the link is down. The readout, the summary, the dashboard telemetry, and the ride trace use the strap's bpm when it has one, and the trainer's bpm otherwise. `HeartRateConnected` and `HeartRateLost` fire once per transition. A strap drop does not touch the trainer or the grade.

**Pairing rows.** `pairing` returns the list, strongest first, ties by name then id. `signal_bars` maps RSSI to 0..=4 and `signal_word` is the label. Unknown RSSI is 0 bars. A trainer stays for `PAIRING_HOLD_S` (8 s) after it was last seen. `remembered` flags `last_trainer_id`. `search_again` clears the pairing list and asks the shared scanner to keep discovering. It does not drop the trainer GATT session. Each row carries `ftms`, `cycling_power`, and `fec` from the advertisement. A device can take resistance when `ftms` or `fec` is set. A row with only `cycling_power` is a power meter.

**Summary.** `summary` at any time, then `end_ride` to freeze it. `end_ride` also sets a controlled trainer back to 0 % grade. Ticks after that do not move the bike until `restart`, which clears the totals. Elapsed time is the ride clock. Moving time is time spent above 0.5 m/s. Ascent is elevation gained, not the course total. Average power includes known zeros and leaves out time while the link was down. `energy_j` is that same power integral, in joules. `energy_kcal` converts it with the cycling shortcut that 1 kJ of work is about 1 kcal. Maximum power is the highest full 1-second average, not one sample. Average cadence ignores zeros. Heart rate is reported only when a strap covered at least 5 seconds and 10 % of the elapsed time; then `average_heart_rate_bpm` and `max_heart_rate_bpm` feed the FIT file and the ride-summary list. Without that coverage the summary omits heart-rate rows rather than guessing. `laps` has each lap's time, average power, and average speed, including a partial lap when the ride ended before the next line crossing. `completed_laps` counts only laps whose start line was crossed; ending on lap 1 without a crossing leaves it at zero even though `laps` may still hold that partial lap.

**Title card.** `course_facts` for the name, length, and ascent. `connection` for the trainer mark.

**Title screen.** With `hold_at_start`, the title rail shows **Trainer**
and **Heart rate** as top-level rows (same pairing entry points as Pause).
A new session starts in `Riding`, so a game that never calls these keeps moving. `hold_at_start` zeros the ride and waits in `Ready`. It also clears workout ERG hold and sends flat grade on a connected controlled trainer, including when the rider opens or joins a room mid-ride (`prepare_for_room` calls `hold_at_start`). Workouts are not ticked in `Ready`, so that clear is what lets grade 0 through instead of `send_grade` returning while ERG was still held. In `Ready`, `tick` still scans, pairs, updates `readout`, and publishes the dashboard, but distance, the ride clock, laps, and `summary` stay put, and a controlled trainer is sent grade 0. Pedalling does not move the bike. `begin_ride` leaves `Ready` and starts the clock from zero. It does nothing in `Riding` or `Ended`. `end_ride` is `Ended`, and `ride_ended` agrees. `restart` still clears the ride and runs it (`Riding`), and it clears workout ERG and sends flat grade the same way. `phase` reports the three.

**Course picker.** `course_catalog` is built once in the background at startup and cached from the default catalog: shipped built-in JSON routes as `CourseChoice::json_route`, one **Random closed loop** generator card, and **Endless Road** (seed 1 by default). `register_routes` skips ids already in that catalog. A scanned extra with `catalog.builtin` inserts by `catalog.order`; other scanned routes append. Each row has length, ascent, grade range, theme, and at most 64 profile points. The generator row (`generator_card` on [`CourseOption`]) opens stepper rows for terrain, theme (`alpine`, `desert`, `farmland`), distance (`2`–`100` km), and seed; new builds use `generate_organic`. Stepper arrows only edit a draft choice. **Preview route** rebuilds that draft on a background thread (`request_generator_preview` / `poll_generator_preview`); **Build route** loads the committed choice through the existing background loader; **Cancel** or `close_generator_preview` drops the draft without touching the catalog. The catalog row changes only on `commit_generator_preview` or when a finished background load calls `store_generator_road`. Organic closed-loop geometry is cached process-wide by terrain, distance, and seed so a theme-only edit or a previewed route can reuse the same centerline; theme and mood still come from the choice after the lookup. Endless previews the first 10 km only (`length_m` in the card is that window, not a lap). `set_course` builds the choice (`build_road`; endless uses `Ride::on_path`), resets the ride to zero, keeps the current phase and the trainer, refreshes facts, the road ahead, the summary, and the lap length, tells the dashboard, and queues `CourseSelected`. A failure leaves the old course and returns a sentence. Endless cannot reverse (`course_reversed` stays false) and is solitary (no bots). Saved settings use `endless = true` and `seed` under `[course]`. Multiplayer rejects Endless for now. `reroll(index)` bumps the seed on the generator card or Endless (`None` for JSON routes or a bad index) and does not change the ride. A JSON route's `theme_name`, `mood_name`, `label`, and `description` come from the loaded pack. Saved generated rides record `theme` and `geometry` (`organic` or omitted for locked v1 `generate`); older files with only `terrain`, `distance_km`, and `seed` still load as v1 and keep the desert-or-alpine theme rule.

**Toasts.** `drain_events`. The queue holds 32 and drops the oldest. It reports a trainer connecting, the link dropping, a reconnect, control refused, a lap finished, a dashboard bind failure, `save_settings`, `note_settings_load` when the file was damaged, `CourseSelected`, and `CourseUnavailable` when a saved course could not be built.

**Dashboard course.** The dashboard profile follows `set_course`. `GET /api/course` returns the new outline, and an open page refreshes it.

**Music.** `settings().music_volume` is 0 to 100, default 60. `settings().music_folder` is the rider's folder, or absent. `missing_music_folder` is that path when it is not on disk.

**Power hint.** `SIM_POWER_STEP_W` is 25 W. The simulated-rider mockup still draws ±10 W.

## Segments, ghost, fish, and badges

`play` is the per-frame snapshot: one lap of segments, the open segment, the ghost, fish within about 150 m, the combo, and the powerup slot. `set_lane_position` takes a slot from 0.0 to 4.0 and is what collects a fish. The game calls it every frame. `activate_powerup` starts the held powerup. `profile` is the lifetime screen. `stored_records` returns every course in `records.toml`, and `profile` also reports golden fish, best combo, record-ride count, and remembered course ids.

`settings.arcade` (default true) turns fish and powerups on. A loaded course may set `arcade: false` on its route JSON; solo rides then keep fish and powerups off even when Settings has them on. Endless and path-only rides with no loaded course still follow Settings only. `settings.ghost` (default true) shows the stored ghost. With ghost display off, the ghost is still recorded. `settings.minimap` (default true) shows or hides the ride HUD corner course map; older files without the key load as true. When the map is on, the HUD builds a rider-centred local window from `Session::path()` and `telemetry.lap_distance_m`, resampling when the rider moves about 8 m from the last window centre. All three keys are missing from older settings files, which load as true.

`records.toml`, `arcade.toml`, and `coach.toml` sit next to the settings file. They are read and written only when a settings path, a rides directory, or `rides_folder` was given, so a test that sets none of those never touches a folder. A file that does not parse does not stop the ride. A failed save is one warning line. `coach.toml` holds the rolling peak-power curve, fitted CP and W′, phenotype, and aerobic-decoupling rollups; see [`coaching.md`](coaching.md). Optional `resting_hr_bpm`, `max_hr_bpm`, and `lthr_bpm` in `settings.toml` personalize heart-rate zones when a strap is connected.

By default, only a **real** connected-trainer ride updates those files and writes a FIT file. Segment clocks, HUD splits against stored bests, fish, ghosts drawn from prior records, and live coaching still run on every ride. On the title screen, **Start** and **Ride again** wait for a connected real trainer when the process expects Bluetooth (`trainer_source_real`) and a link is wanted or remembered (`last_trainer_id`, scanning, or connecting). `--fake-trainer` and `--no-bluetooth` keep the old immediate start. Having no remembered trainer still starts on keyboard power. Godot polls [`Session::ready_to_begin_recorded_ride`] each frame and begins automatically when the link reaches **Connected**. If the remembered trainer never appears, the wait ends after [`REMEMBERED_TRAINER_WAIT_S`] and pairing opens so the rider can retry or pick a trainer. Together countdown start is unchanged. Each new recording resets a **virtual / untracked** flag: it starts set when the process trainer source is not real (`--fake-trainer` / `--no-bluetooth`) or the power source is not a connected trainer yet. Any riding tick on the simulated rider, or an explicit `disconnect()` back to the keyboard mid-ride, sets the flag for the rest of that activity. A mixed ride (keyboard then trainer connect, or trainer then disconnect to keyboard) stays virtual: mixed watts are not saved. A mid-ride radio drop is not virtual: `using_trainer` stays true and watts stay at 0 until samples return. When the flag is set, persistence is off unless the rider opted in with `--track-simulated` / `Session::set_track_simulated(true)` (local files only; Strava still skips virtual activities). `save_ride` queues `RideNotSaved` with reason `Not saved: virtual trainer` when persistence is off for that reason. A new recording after **Ride again** / `restart` clears the flag when a real trainer is already the source.

### Broken TOML beside settings

Each player file keeps its own load policy when bytes on disk cannot be used. Nothing in this list rewrites a broken file unless the policy says so.

| File | When load fails | On disk after load |
| --- | --- | --- |
| `settings.toml` | In-memory defaults; a warning names the problem | Original bytes left unchanged |
| `records.toml` | Empty records; corrupt file moved to `<name>.bad` | Fresh empty `records.toml` when quarantine succeeds |
| `arcade.toml` | Fresh profile; corrupt file moved to `<name>.bad` | Fresh profile written when quarantine succeeds |
| `strava.toml` | Empty store with a corrupt flag for the UI | Original bytes left unchanged |

Quarantine for records and arcade uses `pp_core::quarantine_broken_file`: only a regular file is renamed, and an existing `.bad` sibling is replaced first.

A JSON route takes its records key, badge id, and layout seed from pack metadata on `route.json`. When a field is omitted, the records key is `route:{id}`, the badge id is the folder id, and the layout seed is FNV-1a of the folder id. Shipped packs set `records_key` to `route:{id}` and their own seeds and badge ids. Reverse appends `:rev`. `play.rs` and `group.rs` read those values through the C1 resolvers. A generated route's record key is the terrain name, the distance in kilometres, and the seed, so two deserts do not share records. The badge for riding every course uses the ids listed in [arcade.md](arcade.md): built-in route ids (`penguin_pass`, `millbrook_crossing`, `redrock_caldera`, `lonely_road`) plus generated terrains (`flat`, `rolling`, `mountain`, `desert`). Fish on Penguin Pass use the pack seed. A generated route uses its own seed.

Segments and the ghost advance only while the phase is `Riding`. The ghost replays from the start of the ride. `GhostBeaten` fires when the first lap beats the stored lap. A powerup changes the rider profile used for that frame's physics only. Trainer grade, recorded watts, and the FIT power channel stay as measured. `pp-segments` has no assisted flag, so a segment or a first lap ridden while a powerup was active is shown, and it is not stored as a best or as the ghost.

Every other climb or sprint finish sets `capture` on `SegmentFinished`. The first climb or sprint after a course opens is a shot. Laps are not, and a lap finish does not consume a turn. A stored record and `capture` are independent; powerups do not suppress the shot. The session picks the PNG path with `screenshot_path`; Godot writes the file.

At the end of a ride the session adds the distance, ascent, time, fish, best combo, course, Penguin Pass laps, and whether a clean segment record fell to the profile, using the local date from `set_utc_offset_minutes`. Each new badge is a `BadgeEarned` event when that ride is tracked. The ride summary includes the fish count, the best combo, and each segment finish (name, time, and whether it was stored).

## Bots, workouts, and Strava

`settings.bots_count` is how many cast riders share the road, from 0 to 24, default 8. The peloton takes the first four, eight, or twelve names from the pinned table; counts above twelve still mean twelve on the road. With `bot_riders` at `classic`, every bot uses a Tier-1 human preset from the cast table (`nils`, `sigrid`, `henrik`, `maya`, or `tomas`). With `bot_riders` at `all`, fixed slots in the twelve-rider table swap to Penguin, Goblin, Orc, Yeti, and Cyber-Rider; extra slots can cycle those characters too. Each bot still carries its own cosmetic `bike` id from the cast row. Player `bike` and `bot_riders` changes apply when the peloton is next rebuilt (course load, restart, or count change). Pack power scales from your FTP, rider mass, and `bot_power_pct` (default 50, range 1 to 100). At the default rider profile the scale is `0.5`, so cast watts run at about half the authored table; each bot keeps its relative watts on the table. At 100% trim the scale is `1.0` and watts match the authored cast. Changing FTP, mass, or `bot_power_pct` mid-ride rescales the peloton in place without resetting ids or distances. Bots do not follow your live watts. `0` leaves the local peloton empty. On a solo ride `play().bots` is then empty and the draft saving is 0. Otherwise the peloton is rebuilt when the course loads, the ride restarts, or the count changes. In a shared ride the draft factor is the smaller of that peloton and any remote rider. A client passes a count of 0 into the peloton for the ticks it is a guest, and does not write that 0 back to settings. In a shared ride the host scales bots from the host's FTP, mass, and `bot_power_pct`. Shipped built-in loops use the C1 layout seed (Penguin Pass `1` when the compatibility table applies). A generated route uses its route seed. The seed no longer chooses who is on the road; it only jitters start spacing and the power-wave phase. Each riding frame multiplies the bike's drag area by the draft factor, after any powerup drag scale, then steps the bike, then moves the bots. `draft_saving_pct` is `(1 - draft_factor) * 100`, rounded, and capped at 40.

`settings.time_of_day` is `auto` (the default), `day`, `dawn`, `sunset`, or `night`. `settings.weather` is `clear` (menu label Sunny, the default), `auto`, `light-clouds` (Light clouds), `cloudy` (Medium clouds), `heavy-clouds` (Heavy clouds), `rain`, `snow`, or `fog`. Missing, blank, or unknown text loads as `clear`. Older files that list only the former cloud and rain ids still load; the settings comment and the ride menu accept `light-clouds` and `heavy-clouds` as well. `auto` drifts across eight concrete stages in `pp-world`; a fixed weather id stays on that preset while `ride_atmosphere` eases coverage, density, and wind between changes.

`workouts` lists the built-in plans, then every `.zwo` file in `workouts` next to the settings file. `select_workout(None)` is a free ride. `select_workout(Some(id))` reloads that plan from the start. `start_ftp_test` selects `ramp-test` and Tuning Loop. An unknown id is left as it was. `set_workout_bias` nudges targets by -25 to +25 percent. A ramp test ignores the nudge. `skip_workout_step` moves to the next step. While the phase is `Riding`, the plan is ticked. When the ERG helper says to send a number, the session sends `TrainerCommand::SetTargetPower` and does not send grade. `None` releases ERG and grade commands resume. `hold_at_start`, `restart`, and room prep clear ERG hold and send flat grade so title `Ready` can send grade 0; see [workouts.md](workouts.md). `play().workout_erg_w` is the last target that was sent. `control_trainer` false still sends nothing. `accept_ramp_ftp` stores the new FTP and writes the settings file when a path is known. The summary carries `workout_result` after the plan ends. The summary **Use N W as FTP** row and `suggested_ftp_w` are omitted when the ride was not saved (virtual / untracked); see [coaching.md](coaching.md).

`settings.strava_auto_upload` defaults to true. The Strava store is `strava.toml` next to the settings file, and it is opened only when a settings path or rides directory was given. No request is made until connect or upload. Each `tick` drains Strava events into the ride event queue, including after the ride has ended. Auto-upload and `upload_last_ride_to_strava` send a FIT only for a non-virtual ride with a real process trainer source (Godot `TrainerMode::Real`). Simulated rider, `--fake-trainer`, `--no-bluetooth`, mixed keyboard-and-trainer, and mid-ride `disconnect()` back to keyboard rides do not post, including FIT files written under `--track-simulated`. `set_strava_endpoints` is for tests that point the link at a local server.
