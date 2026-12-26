# Ride, trainer mode, and summary fixes

Workouts, ride-together guests, post-ride summary, Strava UI, Endless
together, and title **Start** gating had gaps between what the standing
docs promised and what the session, trainer engine, and Godot layers did.
**V1** virtual-ride persist landed (supersedes **O1**). **E2** (ERG clear on
hold / restart / room prep) landed after **E1**. **G1**, **G2**, **S2**,
**N1**, and **V1b** landed in the working tree. **H1** standing-start trace and
CSC confirming ride are **done**. From **H1**, **0.5 m/s** low-speed floor and
Tacx cadence merge **landed**; HUD/FIT still ignore trainer wheel speed and
**2.105 m** stays diagnostic ([speed-and-distance.md](speed-and-distance.md)).
**Neo launch feel** confirmed on the bike by feel (no new `--trace` for that
step).

## Status

**Landed in the working tree:** **E1** (trainer grade vs ERG mode-switch
dedup; [bluetooth.md](bluetooth.md) mode-change sentences); **S1** (summary
average speed uses `moving_s`, aligned with FIT and [recording.md](recording.md));
**D1** (Neo trace facts, override decisions, and standing-doc pointers in
[bluetooth.md](bluetooth.md), [trainers.md](trainers.md),
[trainer-trace-plan.md](trainer-trace-plan.md), [recording.md](recording.md),
[AGENTS.md](../AGENTS.md)); **O2** (CPS and FE-C page 25 merge; newer sample
wins; [bluetooth.md](bluetooth.md) rewritten); **O3** (live mass via
`set_masses`, FE-C page 55 and parallel Wahoo / Zwift / FTMS paths); **O1**
(any-tick `ride_used_trainer` latch in `persist_ride_progress` /
`note_ride_power_source`; [session.md](session.md) any-tick persist paragraph
— **superseded** by **V1**); **V1** (`ride_virtual` replaces
`ride_used_trainer`; persist when `!ride_virtual || track_simulated`;
Strava when `!ride_virtual && trainer_source_real`; `save_ride` queues
`RideNotSaved` `Not saved: virtual trainer`; [session.md](session.md),
[recording.md](recording.md), [strava.md](strava.md),
[segments.md](segments.md) updated — supersedes **O1**); **E2**
(`clear_workout_erg_for_hold` on `hold_at_start` and `restart`;
`prepare_for_room` already calls `hold_at_start`; hold, restart, and
`host_room` while workout ERG covered in `pp-session` tests;
[workouts.md](workouts.md) and [session.md](session.md) updated); **G1**
(`together_leave` and `end_ride` restore guest prefs and queue
`RoomCourseInstalled`; reconnect / handshake paths still call
`leave_room_internal(false)`; [session.md](session.md),
[multiplayer.md](multiplayer.md)); **G2** (Godot already reloads the closed
course world on `RoomCourseInstalled` via `rebuild_world_for_room`, including
after guest restore on Leave, Leave group, and End ride — no Godot code
change required; [game.md](game.md), [multiplayer.md](multiplayer.md));
**S2** (`Group.clear_uploaded` on new recording; per-file `was_uploaded`
stays the duplicate guard; [strava.md](strava.md)); **N1** (Endless host and
join refused with `RoomRefused` toast before room prep; no Endless together
wire format; [multiplayer.md](multiplayer.md)); **V1b** (title **Start** and
**Ride again** wait on `ready_to_begin_recorded_ride` when a real trainer is
expected; Godot uses one `start_when_ready` flag for course-load wait and
trainer wait; [session.md](session.md), [game.md](game.md)).

**H1** standing-start trace captured (`target/traces/20261226-114933`). Agents
do not open BlueZ or ride real trainers for verification.

This page is the work history. Standing behaviour lives in
[workouts.md](workouts.md), [session.md](session.md),
[multiplayer.md](multiplayer.md), [recording.md](recording.md),
[ui.md](ui.md), [bluetooth.md](bluetooth.md), and the other pages named
below. Each code slice rewrites only the sentences that slice changes.
Do not rewrite whole standing pages from this todo alone.

## Neo 2T trace facts (double-checked)

Folders on this machine: `target/traces/20261226-102313` (before CSC wheel
capture), `target/traces/20261226-104313` (after), `target/traces/20261226-120418`
(one gear, CSC confirming ride), and `target/traces/20261226-114933` (standing
starts). Aborted ready-only captures (trainer connected; never
`phase=riding`; not analysis rides): `20261226-114204` (~154 s) and
`20261226-114618` (~27 s). The Tuning Loop trace campaign on this setup is
complete ([trainer-trace-plan.md](trainer-trace-plan.md)).

- Connect: `Tacx Neo 2T 56327`, services include Cycling Power and FE-C,
  no FTMS, no Heart Rate service on the trainer; `telemetry=cps control=fec`.
- FE-C pages 16, 25, 51, 55, 71, 252 appear in `ble.csv`. Notification
  checksum matches **ANT XOR** (example page 16 `a4094e051019dc7e0000ff2496`).
  Writes observed: page 55 user configuration, page 51 grade 0, page 252
  road-feel.
- Every page 16 heart-rate byte was `0xFF` (invalid); live bpm in `ride.csv`
  came from the strap.
- **CPS vs page 25 while `telemetry=cps`:** on `20261226-104313`, CPS median
  gap **~240 ms** (not ~1 Hz) and page 25 **~300 ms**; both streams were live
  for the whole Tuning Loop ride. **O2 landed:** `apply_fec` in
  [`session.rs`](../crates/pp-trainer/src/session.rs) applies page 25 when
  `telemetry` is `cps` or `fec`; power and cadence follow the newer sample.

## Override decisions (code later; WHY recorded here)

### O1. Persistence latch — **landed**, then superseded by **V1**

**History (landed):** Replaced the old every-riding-tick rule with an
any-tick latch: `ride_used_trainer` sets on any riding tick with
`using_trainer`; `persist_ride_progress()` is
`ride_used_trainer || track_simulated`; `ride_strava_eligible()` also
requires `trainer_source_real`. [session.md](session.md) documents the
any-tick rule.

**Why superseded:** The user rejected mixed/virtual recording. O1 still saves
keyboard watts into FIT and `records.toml` after a later trainer connect, and
after **disconnect** back to the simulated rider when the ride had already
used the trainer. `--fake-trainer` can still set `using_trainer`, so local
FIT and records can be written even though Strava is skipped — simulated
training data on disk. See **V1**.

**Double-check:** Neo Tuning Loop traces on `20261226-102313` and
`20261226-104313`: first `phase=riding` row on each is already
`source=trainer` `link=connected` (no `source=sim` riding rows). **V1** would
still have saved those rides.

### V1. Virtual-ride persist — **landed** (supersedes O1)

**WHY:** A saved ride must be a **real** ride. O1’s any-tick latch treats
“touched a trainer once” as enough to persist the whole activity, including
sim watts before connect and after disconnect-to-keyboard, and allows
`--fake-trainer` progress on disk. Keyboard preview and fake trainers are
normal tools; the game cannot prove a BLE peer is a real bike. Enforce only
sources we know are virtual.

**Rule (landed):** `ride_virtual` replaces O1’s `ride_used_trainer`. Persist
when `!ride_virtual || track_simulated`. Strava when `!ride_virtual &&
trainer_source_real`. Flag virtual when any recording tick used sim power,
non-real process trainer source, or mid-ride `disconnect()` to keyboard. A
real trainer drop/reconnect is **not** virtual.

Virtual activities do not write FIT, `records.toml`, arcade stores, coach
peaks, or Strava unless `--track-simulated` writes local dev files; HUD,
coaching, and summary still run. `save_ride` queues `RideNotSaved` with
`Not saved: virtual trainer`. Mixed keyboard-then-trainer stays virtual
for the whole activity.

**V1b (landed):** Title **Start** and **Ride again** wait until
`ready_to_begin_recorded_ride` when the process expects a real trainer.
Godot collapses course-load wait and trainer wait into one `start_when_ready`
flag ([session.md](session.md), [game.md](game.md)).

### O2. Page 25 while CPS is open — **landed**

**WHY NOT** “CPS is ~1 Hz so ignore page 25”: on this Neo, CPS and page 25
both arrived throughout the ride at sub-second gaps. Dropping page 25 threw
away live power and cadence for no gain.

**Rule (landed):** when both Cycling Power and FE-C page 25 are present, keep
both; power and cadence follow the **newer** sample. CPS remains the fallback
when page 25 is absent. **H1** capture (`20261226-114933`) also motivated
cadence fill while CPS is 0 and ignoring page 25 above **180 rpm** (see
[bluetooth.md](bluetooth.md)), plus **`LOW_SPEED_FLOOR_MPS` 0.5 m/s** in
physics. Neo launch feel confirmed on the bike by feel.

### O3. Trainer mass frozen until reconnect — **landed**

**WHY:** settings mass updated on-screen physics immediately, but FE-C page
55 on connect sent spawn-time rider/bike weight until reconnect.

**Rule (landed):** connected controlled trainer gets new masses without
reconnect (`set_masses`, FE-C page 55 and parallel wires). See
[bluetooth.md](bluetooth.md) / [session.md](session.md).

### Not overridden

- Neo has no HR sensor; strap stays separate.
- HUD km/h stays game physics; CSC **2.105 m** stays (confirming ride done;
  diagnostic trace only).
- Pause keeps ticking.

## What was broken

### F1. ERG release can leave a controlled trainer loaded

[workouts.md](workouts.md) says `watts: None` releases ERG and grade
resumes; one second of not pedalling drops the target so a stopped crank
is not loaded. [session.md](session.md) says Ready sends grade 0 and
`end_ride` sets a controlled trainer back to 0%.

Code:

- Session `apply_erg(ErgSend::Release)` in
  [`session_play.rs`](../crates/pp-session/src/session_play.rs) only
  calls `group.note_erg(None)`. The same tick, `Session::tick` then
  `send_grade`.
- Trainer engine `flush_grade` in
  [`session.rs`](../crates/pp-trainer/src/session.rs) skips a write
  when the new grade is within `min_grade_delta_pct` (0.1) of
  `last_sent_grade`.
- `flush_power` skips when `last_sent_power == watts`.
- Sending target power does not clear `last_sent_grade`. Sending grade
  does not clear `last_sent_power`.
- On a flat or unchanged grade (Tuning Loop, title grade 0), release
  then `SetGrade` of the same number writes nothing, so FE-C/FTMS/Wahoo/Zwift
  can stay in ERG.
- `end_ride` calls `send_flat_grade()`. If last grade was already 0,
  that write is also skipped. FE-C/Wahoo/Zwift `stop()` force a flat
  write on disconnect; FTMS leaves grade 0 to the caller.
- Session test `a_workout_sends_target_power_then_releases_to_grade` in
  [`group.rs`](../crates/pp-session/src/group.rs) uses the sim trainer,
  which stores every command and does not apply BLE dedup. FakeTrainer in
  session tests also ignores target-power writes.

**E1** landed: mode-switch dedup in the trainer engine. **E2** landed:
`clear_workout_erg_for_hold` on hold and restart (room prep via
`hold_at_start`) so Ready and room prep do not keep workout ERG on an
unchanged flat grade.

### F2. Guest leave / end_ride did not restore the solo course — **fixed by G1 / G2**

[session.md](session.md) and [multiplayer.md](multiplayer.md) require
leaving through `leave_room`, `together_leave`, or `end_ride` to restore the
guest's saved course, direction, time of day, weather, arcade flag, and bot
count and to queue `RoomCourseInstalled` for the solo course.

**Was wrong:** `together_leave()` called `leave_room_internal(false)` and
skipped `restore_guest_prefs`. `end_ride` called `together_leave()`. Godot
Leave and Leave group used that path. Reconnect handshakes correctly kept
`leave_room_internal(false)` so the host course stayed until the guest fully
left.

**Landed:** **G1** — `together_leave()` restores via `leave_room_internal(true)`;
`restore_guest_prefs` reinstalls the guest road and queues
`RoomCourseInstalled`. Handshake/reconnect paths still pass `false`.
**G2** — Godot already handled `RoomCourseInstalled` with
`rebuild_world_for_room`; guest restore events use the same path. Standing
pages in [game.md](game.md), [session.md](session.md), and
[multiplayer.md](multiplayer.md) describe restore on Leave, Leave group, and
End ride.

### F3. Summary average speed — **fixed by S1**

[recording.md](recording.md): average speed is distance divided by
moving time. Summary painters now use `moving_s` from `RideSummary`
([`summary_rows`](../crates/pp-view/src/shell/rows.rs),
[`summary_figures`](../crates/pp-godot/src/game/adapters.rs)).

### F4. Mid-ride host/join during a workout can keep ERG through Ready — **fixed by E2**

`host_room` / `join_room` while riding call `prepare_for_room` →
`hold_at_start`. **E2** clears workout ERG there (and on `restart`) via
`clear_workout_erg_for_hold` before flat grade in Ready.

### F5. Strava uploaded flag stuck across rides — **fixed by S2**

`Group.uploaded` was set on `StravaEvent::Uploaded` and was not cleared on
new recording. Summary `strava_uploaded` and Godot used it for the post-ride
upload control.

**Landed:** **S2** — `clear_uploaded` runs from `start_recording` (including
via `restart` / `begin_ride`). Per-file `was_uploaded` in the Strava store
remains the duplicate guard ([strava.md](strava.md)).

### F6. Endless Road together — **addressed by N1**

`course_payload` for `CourseChoice::Endless` still sends
`endless_unsupported` with empty JSON; guests cannot install an open-road
payload because there is no together wire format yet.

**Landed:** **N1** — `refuse_endless_together` blocks `host_room`,
`join_room`, `together_host`, and `together_join` before room prep and queues
`RoomRefused` with a toast. [multiplayer.md](multiplayer.md) documents the
refusal; inventing a payload stays out of scope.

### F7. FE-C page 25 ignored while CPS is primary — **fixed by O2**

See **O2** and Neo trace facts. [bluetooth.md](bluetooth.md) describes the
merged CPS + page 25 rule.

## Target

All code rows below landed; **H1** capture and trace-driven floor/cadence fixes
too. Neo launch feel confirmed on the bike by feel.

- **Trainer modes:** Grade and target power are distinct modes. **E1** landed:
  entering one clears the other last-sent cache; mode switch emits a write
  even when the number matches the previous mode write.
- **Guests:** **G1** / **G2** landed — player-facing leave and `end_ride`
  restore guest prefs; Godot reloads on `RoomCourseInstalled`.
- **Summary:** Average speed uses moving time (**S1** landed).
- **Persistence:** **V1** landed — `ride_virtual`; persist when
  `!ride_virtual || track_simulated`; Strava when `!ride_virtual &&
  trainer_source_real`; virtual rides skip disk/Strava unless
  `--track-simulated` for local dev.
- **Telemetry:** **O2** landed — CPS and page 25 when both present.
- **Mass:** **O3** landed — live page 55 and parallel wires.
- **Room prep:** **E2** landed — ERG clear on hold / restart / room prep after E1.
- **Strava UI:** **S2** landed — `Group.uploaded` clears on new recording.
- **Endless together:** **N1** landed — refuse host/join with toast; no wire format.
- **Start gating:** **V1b** landed — wait on real trainer when expected.
- **Standing start:** **H1** captured; floor **0.5 m/s** and cadence merge
  landed; Neo launch feel confirmed on the bike by feel.

## What stays

- Frame loop never waits on Bluetooth or the public network.
- Tests use `--no-bluetooth` and `--fake-trainer`. No automated test
  opens BlueZ.
- Pairing-screen and summary visual layout.
- `was_uploaded` in the Strava store remains the upload duplicate guard.
- **V1** virtual-ride rule in code and
  [session.md](session.md) / [recording.md](recording.md); **O1** latch
  superseded.
- Pause keeps the ride ticking per [session.md](session.md).
- CSC wheel circumference diagnostic and open finite-course odometer
  gaps stay documented product notes.
- Reconnect handshakes keep `leave_room_internal(false)` until the guest
  fully leaves.

## Standing-doc notes

Each code slice updated the matching standing page in the same change.

### [workouts.md](workouts.md) and [session.md](session.md)

- ERG release on unchanged grade: **E1** landed in the trainer engine;
  **E2** landed for Ready / room prep / session paths
  ([workouts.md](workouts.md), [session.md](session.md)).
- **V1** / **V1b** landed: persist, Strava, segment-store, and Start
  gating sentences in [session.md](session.md), [recording.md](recording.md),
  [strava.md](strava.md), [segments.md](segments.md), [game.md](game.md).
- **O3** landed: mass-on-settings in [session.md](session.md).
- **G1** landed: guest restore on `together_leave` and `end_ride` in
  [session.md](session.md).

### [bluetooth.md](bluetooth.md)

- **D1** / **E1** / **O2** / **O3** landed: Neo FE-C verified, CPS + page 25
  merge, mode-switch and live mass documented.

### [multiplayer.md](multiplayer.md)

- **G1** / **G2** landed: guest restore and `RoomCourseInstalled` reload.
- **N1** landed: Endless together refused with `RoomRefused` toast.

### [strava.md](strava.md)

- **S2** landed: `uploaded` latch resets on new recording; `was_uploaded`
  unchanged.

## Work

### D1. Docs bring-forward (Neo traces, overrides)

**Done in docs pass.** [bluetooth.md](bluetooth.md), [trainers.md](trainers.md),
[trainer-trace-plan.md](trainer-trace-plan.md), [recording.md](recording.md),
[AGENTS.md](../AGENTS.md), this file.

### E1. Trainer mode-switch dedup — **landed**

Treat grade and target power as different modes in
[`session.rs`](../crates/pp-trainer/src/session.rs). Mode switch forces a
write even when the grade or watt number matches the last send from the
other mode. [bluetooth.md](bluetooth.md) documents mode changes.

### O2. Merge CPS and FE-C page 25 — **landed**

When both streams are present, page 25 and CPS both write; newer sample wins.
[`session.rs`](../crates/pp-trainer/src/session.rs),
[`session_tests.rs`](../crates/pp-trainer/src/session_tests.rs),
[bluetooth.md](bluetooth.md).

### O1. Persistence latch (`ride_used_trainer`) — **landed (superseded by V1)**

Any-tick latch in `persist_ride_progress` / `note_ride_power_source`;
[session.md](session.md) updated at the time. Superseded by **V1** (landed).

### O3. Live trainer mass — **landed**

`set_masses` on settings change; FE-C page 55 and parallel wires.
[`session_link.rs`](../crates/pp-session/src/session_link.rs), `pp-trainer`,
[session.md](session.md), [bluetooth.md](bluetooth.md).

### V1. Virtual-ride persist — **landed**

**Depends on:** none. **Supersedes O1.**

`ride_virtual` replaces `ride_used_trainer`. Persist when `!ride_virtual ||
track_simulated`. Strava when `!ride_virtual && trainer_source_real`.
`save_ride` queues `RideNotSaved` `Not saved: virtual trainer`.
[session.md](session.md), [recording.md](recording.md), [strava.md](strava.md),
[segments.md](segments.md) updated.

### V1b. Start / Ride again trainer wait — **landed**

`ready_to_begin_recorded_ride` gates title **Start** and **Ride again** when
a real trainer is expected. Godot `start_when_ready` covers course-load wait
and trainer wait. [session.md](session.md), [game.md](game.md).

### E2. Session ERG clear on hold / restart / room prep — **landed**

**Depends on E1** (landed). `clear_workout_erg_for_hold` on `hold_at_start`
and `restart`; `prepare_for_room` already routes through `hold_at_start`.
Hold, restart, and `host_room` while workout ERG covered in `pp-session`
tests. [workouts.md](workouts.md) and [session.md](session.md) updated.

### G1. Session guest restore on together_leave / end_ride — **landed**

**Depends on E2** (landed). `together_leave` uses
`leave_room_internal(true)`; `restore_guest_prefs` queues
`RoomCourseInstalled`. Reconnect paths keep `leave_room_internal(false)`.
[session.md](session.md), [multiplayer.md](multiplayer.md).

### G2. Godot world reload after guest restore — **landed**

**Depends on G1.** Existing `rebuild_world_for_room` on
`RoomCourseInstalled`; docs in [game.md](game.md) and [multiplayer.md](multiplayer.md).
No additional Godot change required.

### S1. Summary average speed — **landed**

Moving time in summary painters; tests in `shell/tests.rs`.

### S2. Strava uploaded flag reset — **landed**

`Group.clear_uploaded` from `start_recording`; [strava.md](strava.md).

### N1. Refuse Endless together host/join — **landed**

`refuse_endless_together` before room prep; `RoomRefused` toast;
[multiplayer.md](multiplayer.md).

### H1. Standing-start hardware trace (human) — **capture done**

Captured `target/traces/20261226-114933` per
[trainer-trace-plan.md](trainer-trace-plan.md). **Landed:** **0.5 m/s**
low-speed floor ([course.md](course.md)) and Tacx cadence merge
([bluetooth.md](bluetooth.md)). Findings in [speed-and-distance.md](speed-and-distance.md).
**Confirmed:** Neo launch feel on the bike by feel (no new trace capture).

## Subagent slices

| Slice | Depends on | Writable files | Worker does |
| --- | --- | --- | --- |
| **D1 docs** | none | docs listed above | **Landed.** |
| **E1 trainer mode-switch** | none | `pp-trainer` `session.rs`, `session_tests.rs`, bluetooth.md | **Landed.** |
| **O2 page 25 merge** | D1 | `pp-trainer` `session.rs`, `session_tests.rs`, bluetooth.md | **Landed.** |
| **O1 persist latch** | none | `pp-session` persist paths, session.md | **Landed**; superseded by **V1**. |
| **O3 live mass** | none | `pp-trainer`, `pp-session`, session.md, bluetooth.md | **Landed.** |
| **V1 virtual-ride persist** | none | `pp-session` persist paths, session/recording/strava/segments docs | **Landed.** |
| **V1b Start gating** | V1 | `pp-session` link/gate tests, `pp-godot` shell/course, session.md, game.md | **Landed.** `start_when_ready`; `ready_to_begin_recorded_ride`. |
| **E2 session ERG clear** | E1 | `pp-session` course/files/room/play/tick, workouts.md, session.md | **Landed.** Clear ERG on hold/restart/room prep. |
| **G1 guest restore** | E2 | `pp-session` room/play, multiplayer.md, session.md | **Landed.** Restore on together_leave / end_ride. |
| **G2 Godot guest world** | G1 | multiplayer.md, game.md (Godot path already correct) | **Landed.** Rebuild on `RoomCourseInstalled`. |
| **S1 summary avg speed** | none | pp-view rows, pp-godot adapters | **Landed.** |
| **S2 Strava flag** | none | group.rs, session_files.rs, strava.md | **Landed.** Clear uploaded on new recording. |
| **N1 Endless refuse** | none | session_room, session_misc, events, multiplayer.md | **Landed.** Toast refuse Endless together. |
| **H1 standing-start trace** | none | none | Capture **done**; floor + cadence **landed**; feel confirm **done**. |

### Order

```text
Landed:        D1, E1, E2, S1, S2, O2, O3, O1 (superseded), V1, V1b,
               G1, G2, N1, H1 trace + floor/cadence fixes + Neo launch feel
```

All code slices on this todo are landed. **H1** capture, trace-driven fixes,
and rider launch-feel confirmation on the Neo are done. Agents do not open BlueZ.

## Checks

After each code slice (historical; all code slices above are landed):

```text
CRATE=pp-trainer ./x test    # E1, O2, O3
CRATE=pp-session ./x test    # V1, V1b, E2, G1, S2, N1
CRATE=pp-view ./x test       # S1
./x typecheck
./x lint
```

Agents never open BlueZ for hardware rides.

## Investigated, not in this todo

- **CSC wheel circumference 2.105 m vs Neo trace:** confirming rides done;
  **constant unchanged** — diagnostic only per [speed-and-distance.md](speed-and-distance.md).
- **Open finite course odometer past the finish:** documented product gap.
- **Pause keeps the ride ticking:** [session.md](session.md).

## Out of scope

- BLE discovery and connect (see [ble-fix-todo.md](ble-fix-todo.md))
- Pairing-screen, HUD, or summary visual restyle
- Inventing an Endless Road multiplayer wire format
- Changing FIT moving-time semantics
- ANT+, OS pairing UI, Garmin secure-mode / Multi-Link
- Agents opening BlueZ or riding hardware for verification
- Bundling multiple unrelated slices into one worker prompt