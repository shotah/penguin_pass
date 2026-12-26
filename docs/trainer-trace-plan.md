# Real-trainer trace & hardware test plan

The **Tuning Loop campaign on this Garmin Tacx Neo 2T / Garmin HRM600 /
Zwift controller setup is complete.** Every pass the rider could run on
this hardware is captured or confirmed. The docs below stay as a **re-check
protocol** after a link or physics change — they do not ask for another
Tuning Loop ride on this bike unless something in that stack changes.

Completed analysis rides under `target/traces/20261226-*`: `102313` (before
CSC wheel capture), `104313` (after), `114933` (standing starts),
`120418` (one gear, circumference confirming). **Standing-start** and
**one-gear confirming** findings live in
[speed-and-distance.md](speed-and-distance.md). Trace `114933` drove two
landed fixes: **`LOW_SPEED_FLOOR_MPS` 0.5 m/s** (was 1.0;
[course.md](course.md)) and **Tacx cadence** rules (page 25 fills while CPS
cadence is missing or 0; page 25 cadence above 180 rpm ignored;
[bluetooth.md](bluetooth.md)). **Rider confirmation** of launch feel on
the Neo is **done** — confirmed on the bike by feel after those fixes (no
new `--trace` for that step): the rider reported it is nicer to see the
rider take off sooner.

**Aborted title/ready captures** (trainer connected; never entered
`phase=riding`; not missing analysis rides): `target/traces/20261226-114204`
(~154 s, ready only, HR rows present) and `target/traces/20261226-114618`
(~27 s, ready only, then Neo disconnected).

**Product decision (unchanged):** HUD, FIT, and physics still ignore trainer
wheel speed; `DEFAULT_WHEEL_CIRCUMFERENCE_M` stays **2.105 m** — trace
trainer columns stay **diagnostic only** (same pattern as Zwift, Rouvy, and
MyWhoosh on a smart trainer).

Outdoor bike on this setup: gravel crossover on **700×33** tyres. The Neo
is direct-drive: CSC wheel ticks are the trainer's **virtual** wheel, not
that outdoor tyre. Do not read the code default 2.105 m (700×25) as if it
were measuring the bike's tyre.

A real ERG workout on the Neo 2T has been ridden. **Tuning Loop**
speed-and-distance traces include `target/traces/20261226-102313` (before
CSC wheel capture), `target/traces/20261226-104313` (after),
`target/traces/20261226-120418` (one gear, circumference confirming ride),
and `target/traces/20261226-114933` (standing starts). CSC wheel ticks fill
trace `trainer_speed_kph` and `trainer_distance_m`. Cadence on the Tacx path
is described in [bluetooth.md](bluetooth.md).

No agent connects to real Bluetooth devices. Every step below is run by
hand when you are on the bike.

## 1. Standing-start acceleration trace

**Capture complete:** `target/traces/20261226-114933` (four standing starts on
Tuning Loop). **Landed from the trace:** low-speed floor **0.5 m/s** in
`pp-course` physics (was **1.0 m/s**) and the Tacx cadence merge above.
**Confirmed on the bike:** launch feel after those changes. The rider reported
it is nicer to see the rider take off sooner (feel-only confirmation; no new
`--trace` capture). M2 standing-start launch feel in [roadmap.md](roadmap.md)
is closed.

Why riders care: the bike can feel sluggish getting moving from 0 km/h on the
Neo 2T compared to the instant push on the pedals. On the Tacx path, power
merges Cycling Power with FE-C page 25 when both are open (`telemetry=cps` or
`fec`); the newer power sample wins. Cadence from page 25 fills only while CPS
cadence is missing or 0, and page 25 values above 180 rpm are ignored
([bluetooth.md](bluetooth.md)).

**Findings from `20261226-114933`:**

- Power packets were live (CPS gap ~240 ms, page 25 ~300 ms).
- CPS cadence stayed **0** for ~**1.6–3.8 s** on three of four starts (CPS
  cadence needs two crank events).
- Page 25 put **197 rpm** on the wire while the bike was stopped (ignored above
  180 rpm in software).
- Game speed **lagged** trainer wheel speed in the first ~3 s of starts.
- `sample_age_ms` in `ride.csv` is still **blank** (the writer leaves the
  column empty).

Tuning Loop traces `target/traces/20261226-104313` (and the earlier
`20261226-102313`) showed both CPS and page 25 live for whole-ride segments.

**Protocol (re-check after a change):** about 3 minutes on the bike.

1. Start the game with tracing on:
   ```bash
   ./x play --trace
   ```
   The terminal prints the output folder, e.g.
   `target/traces/20261121-093000/`.
2. Pair your **Tacx Neo 2T** (if it does not reconnect automatically).
3. Pick **Tuning Loop** (true 0% grade, so hill grade does not mix into the start test)
   and press **Start ride**.
4. Do **three standing starts**:
   - Sit completely still (0 rpm, 0 W) for **5 seconds** so the bike
     comes to a full stop.
   - Push hard out of the gate for **10 seconds** (standing or firm
     seated start).
   - Stop pedalling and let it coast back to 0 km/h.
   - Repeat twice more.
5. Finish with **~45–60 seconds of steady pedalling**, then pause and
   **End ride** (so the trace flushes cleanly and a FIT file is written).

What we will inspect in `target/traces/<timestamp>/`:

- `ble.csv`: exact arrival timing and payloads of CPS vs FE-C pages
  (especially page 25 instantaneous power and page 16 wheel speed) at
  the moment your foot goes down.
- `ride.csv`: `sample_age_ms`, `power_w`, `trainer_speed_kph`,
  `game_speed_kph`, and `game_accel_mps2` across the first 3 seconds of
  each start.

From `ble.csv` and `ride.csv` you can tell whether standing-start delay is
sparse samples at 0 rpm, CPS warming up while page 25 is also present,
trainer inertia from page 55 mass, or game physics. The 20261226 capture
pointed at CPS cadence warmup, bogus page-25 cadence while stopped, and
early-tick game vs trainer wheel speed — not a missing power stream.

## 2. Tuning Loop campaign checklist (this setup)

**Done on this Neo 2T / HRM600 setup** (no further Tuning Loop ride
required unless the link or physics change):

- **Standing-start acceleration** — `target/traces/20261226-114933`; floor
  **0.5 m/s** and Tacx cadence merge landed; launch feel confirmed on the bike.
- **Speed and distance on a flat lap** — `102313`, `104313`, `120418`;
  game odometer and steady HUD speed validated; CSC confirming ride done;
  default **2.105 m** unchanged ([speed-and-distance.md](speed-and-distance.md)).
- **ERG structured workout** — real workout ridden on this Neo 2T.
- **Heart-rate strap** — Garmin HRM600 live bpm on the console and in FIT.
- **Strava FIT upload** — real ride uploaded with HRM600 heart rate.

**Still open** (not closed by Tuning Loop; Tuning Loop is smooth asphalt and
cannot confirm Neo road-feel shake):

- **Audio mix listen** — ambient, wind, coasting click, optional **Rider
  breathing**; optional on a future ride with headphones or speakers ([roadmap.md](roadmap.md)).
- **Neo road-feel shake** — wooden-boards span on a course with that
  surface; see [trainers.md](trainers.md).

On a **flat re-check** after a link or physics change, warm up, pedal steadily
in one gear on Tuning Loop, then compare `trainer_distance_m` to game
`distance_m` in `ride.csv` without requiring equality.

## 3. Sharing a future re-check

After a link or physics change, paste the new trace folder path into the
chat with a one-line note on how it felt. Analyse `ride.csv` and `ble.csv`
against [speed-and-distance.md](speed-and-distance.md) and
[bluetooth.md](bluetooth.md).
