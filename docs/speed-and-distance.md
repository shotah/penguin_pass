# Ride speed and distance

This doc is the contract for what the HUD, the session odometer, and the FIT
file mean by kilometres and km/h. It ties together the virtual road, the bike
model, and what a smart trainer reports. Related specs:

- [course.md](course.md) — centreline geometry and the force-balance bike model
- [course-height.md](course-height.md) — stored `[x, y, z]` centreline in metres
- [session.md](session.md) — `Session::tick`, trainer difficulty, ride trace
- [recording.md](recording.md) — FIT fields and moving time
- [bluetooth.md](bluetooth.md) — `ble.csv` and link timing on a real trainer
- [trainers.md](trainers.md) — which protocols supply power and wheel speed

## What the numbers mean

| Surface | Quantity | Definition |
| --- | --- | --- |
| HUD speed | km/h | [`Telemetry::speed_kph()`](../crates/pp-core/src/lib.rs): game physics speed in m/s times `3.6`. |
| HUD distance | km | [`format_distance_km`](../crates/pp-view/src/format.rs): `distance_m / 1000`, two decimals below 100 km. |
| Session odometer | m | [`Telemetry::distance_m`](../crates/pp-core/src/lib.rs): total distance ridden this activity along the virtual road. |
| Lap position | m | [`Telemetry::lap_distance_m`](../crates/pp-core/src/lib.rs): distance on the current lap along the centreline; wraps on closed courses. |
| FIT record | m, m/s | Last finite game sample each second: same `distance_m` and `speed_mps` the ride integrated ([recording.md](recording.md)). |
| FIT summary average speed | km/h implied | Total distance divided by moving time (speed above 0.5 m/s, gaps over 5 s excluded). |
| Trace `trainer_speed_kph` | km/h | [`TrainerSample::speed_kph`](../crates/pp-core/src/lib.rs) from the trainer link. Diagnostic only. |
| Trace `trainer_distance_m` | m | [`TrainerSample::distance_m`](../crates/pp-core/src/lib.rs) from CSC wheel revolutions when the trainer reports them. Diagnostic only. |
| Trace `game_speed_kph` | km/h | Game speed after that tick's physics step (same value as HUD on the next refresh). |

**One kilometre in the game is 1000 m travelled along the 3D centreline** of the
active course (or endless path), not horizontal map distance and not trainer
flywheel revolutions.

**8 km/h on the HUD is a game-model speed of `8 / 3.6` m/s** along that same
3D road. Changing trainer difficulty does not rescale HUD speed. Changing
rider or bike mass in settings does change how fast the model moves for a
given wattage.

Power on the HUD and in the FIT file is the sample fed to physics (trainer or
sim). Trainer-reported speed never drives the odometer.

## How distance is calculated

### Centreline and lap length

`route.json` stores a sparse `[x, y, z]` `centerline` in metres. Rebaking
with `./x route-centerline --write` samples about every **10 m** and thins
points within **1.0 m** of the 3D chord ([course-height.md](course-height.md)).
Built-in generators may keep a denser polyline so tight bends keep their
radius floors.

At parse time [`Centerline::parse`](../crates/pp-course/src/centerline.rs)
builds a **centripetal Catmull–Rom** curve through those knots and
tessellates it at [`CENTERLINE_SMOOTH_STEP_M`](../crates/pp-course/src/centerline.rs)
(**0.5 m**). [`Centerline::length_m`](../crates/pp-course/src/centerline.rs)
is the **3D arc length** of that tessellated curve, not the chord length of
the stored knots alone. [`Centerline::horizontal_m`](../crates/pp-course/src/centerline.rs)
is the horizontal planform length along XZ. On a grade the two differ: riding
one 3D road metre can cover less than one horizontal metre of map distance.

[`Course::length_m`](../crates/pp-course/src/course.rs) exposes that 3D length
for a parsed course. Landmarks, grade, and `surface_at` all use **3D travel
metres** in the direction of travel.

### Integrator

[`Ride::integrate`](../crates/pp-course/src/ride.rs) runs each physics substep:

```text
ds = speed_mps * h
distance_m += ds
lap_distance_m += ds
```

Integration is semi-implicit Euler with substeps of at most **0.05 s**. Each
frame, Godot [`integrate_ride`](../crates/pp-godot/src/game/session.rs) calls
[`Session::tick`](../crates/pp-session/src/session_tick.rs) with `dt_s` in
seconds. Non-finite, zero, or negative `dt_s` does not move the bike. A single
step clamps `dt_s` to at most **60 s**.

On a **closed** course, when `lap_distance_m` passes the lap length it wraps
with Euclidean remainder and the lap counter advances. The **odometer**
(`distance_m`) keeps counting up and does not wrap.

On a **finite open** course (`"closed": false`), each step advances
lap distance and the odometer together until both reach `length_m`, then
stops integrating further motion at the finish. The rider does not wrap and
the session does not auto-end at the finish line. After the line is reached,
**lap position and the odometer stay at course length** even if the rider
keeps pedalling ([`open_finite_course_clamps_and_does_not_wrap`](../crates/pp-course/src/ride.rs)).
[`distance_left_m`](../crates/pp-session/src/session_course.rs) reports
`length_m - lap_distance_m` and reaches **0** at the finish. Endless roads
have no `length_m`; both lap distance and the odometer advance without a cap.

Elapsed ride time ([`Telemetry::elapsed_s`](../crates/pp-core/src/lib.rs))
stays at zero until the first sample with power above 0 W, then advances on
every later step including coasting.

### HUD and FIT

The HUD reads `telemetry.distance_m` each refresh. The FIT writer stores the
last finite `distance_m` and `speed_mps` per second ([recording.md](recording.md)).
Those are always the game physics values, not the trainer wheel.

## How speed is calculated

### Power in, trainer speed out

[`Ride::step`](../crates/pp-course/src/ride.rs) advances the model with
`sample.power_w`. Missing power is 0 W. **Trainer `speed_kph` is ignored.**
Game speed comes entirely from the longitudinal force balance and the
integrator.

The session may temporarily scale [`RiderProfile::cda_m2`](../crates/pp-core/src/lib.rs)
for draft and apply arcade mass/drag modifiers for one step
([`step_physics`](../crates/pp-session/src/session_tick.rs)), then restore the
base profile.

### Force balance

Grade percent is rise over horizontal run. Road angle
`theta = atan(grade_pct / 100)`. Point-mass balance
([`acceleration_mps2`](../crates/pp-course/src/physics.rs),
[course.md](course.md) bike model):

```text
F = P / max(v, 0.5 m/s)
    - m g sin(theta)
    - m g Crr cos(theta)
    - 0.5 * rho * CdA * v^2
a = F / m
```

At **0 W** an extra coast deceleration is subtracted from `a` (see
[course.md](course.md)); it fades on steeper descents so the bike can still
roll downhill.

| Constant | Value |
| --- | --- |
| `g` | 9.80665 m/s² |
| `rho` | 1.225 kg/m³ |
| Low-speed floor | 0.5 m/s in the `P / v` term |
| Descent cap | 80 km/h (`MAX_SPEED_MPS`) |
| Substep | at most 0.05 s |
| Max `dt_s` | 60 s |

`m` is rider mass plus bike mass from settings
([`Settings::rider_profile`](../crates/pp-session/src/settings.rs)).
**CdA and Crr default to 0.32 m² and 0.004** and are not settings fields
today. FTP is not an input to this balance.

When the ride has a parsed course, each step multiplies `Crr` by
[`surface_crr_multiplier`](../crates/pp-course/src/physics.rs) for the deck
or bed at the current lap distance ([`Course::surface_at`](../crates/pp-course/src/course.rs)).

Speed is clamped to `0..=MAX_SPEED_MPS` after each substep. The bike does not
roll backwards on a climb.

### Trainer difficulty and HUD grade

[`trainer_difficulty`](../crates/pp-session/src/settings.rs) scales only the
grade **sent to the trainer** (`road_grade * difficulty`). Default is **0.5**.
On-screen grade, physics grade, and HUD speed always use the **real road
grade** ([session.md](session.md)). At default difficulty the legs feel half
the virtual hill while the HUD still shows full physics on the course.

### Typical settled speeds

For the default rider (75 kg + 9 kg, CdA 0.32 m², Crr 0.004), the force
balance settles near **34.2 km/h at 200 W on the flat** and **12.6 km/h at
250 W on 8%** ([course.md](course.md)). Unit tests integrate until speed
matches the solved equilibrium root (with band assertions around those
values).

## What the trainer reports

[`TrainerSample::speed_kph`](../crates/pp-core/src/lib.rs) is **trainer-reported
wheel or flywheel speed**, in km/h. It is informational. Physics does not read
it.

Depending on the link, speed may come from FTMS indoor bike data, Tacx FE-C
general status, Zwift riding data, or similar ([trainers.md](trainers.md),
[bluetooth.md](bluetooth.md)). The trace column `trainer_speed_kph` copies
that field beside `game_speed_kph` so a human can compare
([session.md](session.md)).

**Virtual speed vs wheel speed:** the game simulates a specific 3D road with
a power–drag model. The trainer simulates resistance for a (possibly scaled)
grade on its own flywheel. Default **trainer difficulty 0.5** sends **half
the road grade** to the trainer; HUD speed and physics still use the **full
road grade**. On a climb, flywheel speed and HUD km/h therefore describe
different virtual roads. On a **flat** course both commanded and HUD grade are
near zero, so a **flat steady ride** is the right place to compare them as
observations only.

**CSC:** the trainer session subscribes to Cycling Speed and Cadence.
[`on_csc`](../crates/pp-trainer/src/session.rs) still uses crank revolutions
for the cadence fallback. When the packet carries wheel data, two wheel
readings fill [`TrainerSample::speed_kph`](../crates/pp-core/src/lib.rs) and
[`TrainerSample::distance_m`](../crates/pp-core/src/lib.rs) through
[`wheel_speed_kph`](../crates/pp-ftms/src/csc.rs) and
[`wheel_circumference_m`](session.md) from settings (default
`DEFAULT_WHEEL_CIRCUMFERENCE_M`, 2.105 m). A Neo 2T FE-C page 16 speed of 0
while CSC wheel ticks are moving is not a usable trainer speed; the sample
follows CSC. If CSC has no wheel field, FTMS / FE-C / Zwift speed stays.
HUD speed and ride distance still come from physics. Settings → **Wheel
circumference** (Hardware) steps the same value in metres; it affects
trainer speed and trainer distance only.

**Simulated trainer:** keyboard power does not set `speed_kph`; the field
stays empty unless a test calls `set_speed_kph`. Trace `trainer_speed_kph` is
then blank while `game_speed_kph` still advances.

## What is already checked

| Check | What it proves |
| --- | --- |
| `pp-core` unit test | `speed_kph()` is `speed_mps * 3.6`. |
| Centreline test | A straight 200 m gap yields `length_m` ≈ 200 m. |
| Course test | Penguin Pass closed lap length near the documented value (16500 m ± 10). |
| Physics tests | Flat 200 W and 8% at 250 W integrate to the force-balance equilibrium speed. |
| `Ride` tests | Distance is monotonic; lap wrap keeps `lap_distance_m` inside lap length while `distance_m` grows. |
| Ride trace | `ride.csv` columns `game_speed_kph`, `trainer_speed_kph`, `trainer_distance_m`, `distance_m`, `dt_s` exist ([session.md](session.md)). |
| FIT pipeline | Recorder stores `frame.speed_mps`, `frame.distance_m`, and `frame.elevation_m` from telemetry, and writes `total_ascent` from the one-second altitude rises ([recording.md](recording.md)). |
| Neo 2T rides | Power, hill resistance, ERG, and road feel on FE-C ([trainers.md](trainers.md)). Tuning Loop traces validated game odometer and steady HUD speed; CSC confirming ride done; default **2.105 m** stays diagnostic only ([Findings](#hardware-findings-tuning-loop)). |

**Internal consistency** (model, centreline metres, integrator, HUD, FIT) is
covered by unit tests and trace shape. **Game km and steady HUD km/h on a flat
lap** have been checked against the force balance on hardware (Tuning Loop,
below). **Trainer wheel distance vs game** has been compared on confirming
traces; default **2.105 m** is **not** being changed — trace columns stay
diagnostic. Outdoor GPS is still out of scope.

**Hardware context:** rider's outdoor bike uses **700×33** gravel tyres; the
Neo is direct-drive. CSC measures the trainer's virtual wheel, not that tyre.
Wheel size on a speed sensor or Garmin watch is a different problem from HUD
km/h here (watts → virtual speed on the course).

## Hardware findings (Tuning Loop)

The Tuning Loop trace campaign on this Neo 2T / HRM600 setup is **complete**.
Two aborted folders are **not** analysis rides: `target/traces/20261226-114204`
(ready only, ~154 s, Neo connected, HR present) and
`target/traces/20261226-114618` (ready only, ~27 s, Neo connected then
disconnected). Neither entered `phase=riding`.

Hardware: Garmin Tacx Neo 2T, `telemetry=cps control=fec`, Garmin HRM600.
Outdoor bike: gravel crossover, **700×33** tyres (CSC still counts the Neo's
virtual wheel, not that tyre). Course:
**Tuning Loop** at 0% grade, arcade off (`arcade: false` on the pack; Settings
Fish/powerups may stay on), bots off. Rider mass was set to **82.5 kg** on a
later ride. See [trainers.md](trainers.md) and [bluetooth.md](bluetooth.md).

### Game side (validated)

- One Tuning Loop lap is **~2000 m** of 3D centreline at 0% grade; a completed
  trainer lap reached **~2000 m** on the game odometer.
- Tuning Loop is 0.0 m elevation with 0.0 m ascent, so the FIT's 0 m altitude
  and 0 ascent match the HUD. Latitude and longitude are the fake South Pacific
  track from path position ([recording.md](recording.md)). Strava Virtual Ride
  upload succeeded. Climbing courses write the path elevation and `total_ascent`
  the HUD showed.
- On steady flat segments, HUD km/h matched the force balance for the rider's
  watts and mass (~**210 W** / ~**34.7 km/h** on an early ride; ~**236 W** /
  ~**36.5 km/h** after mass was set to 82.5 kg).
- Whole-ride average speed is lower than steady speed because of start and
  coast; use a **steady segment** for comparisons.
- Lane changes do not change game distance. Shifting does not change game km or
  HUD km/h.

### Trace `20261226-102313` (before CSC wheel capture)

- `trainer_speed_kph` stayed **0.000** for the whole ride.
- `ble.csv`: FE-C page 16 speed bytes were **0 m/s** (not invalid); the page 16
  distance counter stayed at **126**.
- CSC wheel counters **were** moving; the game **ignored** CSC wheel data at
  that time.

### Capture change (landed in software)

- CSC wheel ticks now fill `TrainerSample::speed_kph` and `distance_m`.
- A fresh CSC wheel speed wins over FE-C page 16 zeros.
- Default circumference `DEFAULT_WHEEL_CIRCUMFERENCE_M` = **2.105 m** (700×25).
  Settings → **Wheel circumference** overrides it for CSC conversion.
- HUD, FIT, and physics still use **game** speed and **game** distance only.

### Trace `20261226-104313` (after CSC wheel capture)

- Capture worked: `trainer_speed_kph` and `trainer_distance_m` populated; FE-C
  page 16 speed still **0**.
- At **~2000 m** game distance, trainer distance was **~1785 m** with the 2.105 m
  default.
- Steady trainer/game speed ratio **~0.90** (trainer ~**3.6 km/h** below game
  speed on that segment).
- Cadence buckets did not move that gap much, so shifting was not the main
  error on this ride.
- Implied CSC circumference for distance parity on that ride was **~2.36 m**
  (diagnostic only).

### Trace `20261226-120418` (one gear, confirming ride)

- One gear on Tuning Loop: **no shifts** during the comparison (not necessarily
  top or bottom of the cassette). Cadence mostly ~**62–75 rpm**.
- Game distance **~2305 m**; trainer distance delta **~2008 m** over the ride.
- At **2000 m** game distance, trainer delta **~1749 m** → implied circumference
  **~2.41 m** to match game distance on that lap.
- Confirms default **2.105 m** leaves diagnostic trainer distance ~**10–12%**
  low vs game at ~2 km on these traces.
- **Product decision:** keep **2.105 m**; do not add a setting or change HUD,
  FIT, or physics from this gap.

### Trace `20261226-114933` (standing starts)

- Four standing starts; power live (CPS ~240 ms, page 25 ~300 ms).
- CPS cadence **0** for ~**1.6–3.8 s** on three starts until two crank events.
- Page 25 reported **197 rpm** while stopped (ignored above 180 rpm).
- Game speed lagged trainer wheel speed in the first ~**3 s**.
- `sample_age_ms` in that `ride.csv` was blank; the writer now fills
  session-clock age ([session.md](session.md)).
- **Landed from this trace:** `LOW_SPEED_FLOOR_MPS` **0.5 m/s** (was 1.0) in
  the force balance ([course.md](course.md)); Tacx cadence rules in
  [bluetooth.md](bluetooth.md) / [trainers.md](trainers.md).
- **Confirmed on the bike:** Neo launch feel acceptable after those fixes —
  rider reported it is nicer to see the rider take off sooner (feel-only; no new
  trace). HUD/FIT still ignore trainer wheel speed; **2.105 m** unchanged.

- Shifting can still change trainer wheel speed because CSC follows hub RPM;
  hold one gear for a cleaner trainer comparison. Game odometer validation does
  not require that.

## Gaps

| Gap | Notes |
| --- | --- |
| Trainer wheel odometer vs game lap | CSC capture works; default **2.105 m** leaves diagnostic trainer distance ~**10–12%** low vs ~2000 m game on confirming traces (`104313`, `120418`). **No constant change** — observe only in trace. |
| No written pass/fail for trainer speed | Wheel speed is diagnostic; no product tolerances for trainer vs game. Steady flat ratio ~0.90 observed once. |
| Fixed CdA and Crr | Settings change mass only. Outdoor-equivalent speed for a given wattage depends on default 0.32 / 0.004. |
| Default 50% trainer difficulty | Naive HUD-vs-`trainer_speed_kph` on hills compares different virtual roads. |
| Three distance notions | 3D centreline m (game odometer), horizontal planform m (`horizontal_m`), wheel-revolution distance on the trainer. |
| Power latency and standing start | Trace captured; floor **0.5 m/s** and Tacx cadence merge landed. Neo launch feel confirmed on the bike by feel ([course.md](course.md), [bluetooth.md](bluetooth.md)). |
| CSC wheel circumference | Default **2.105 m** (700×25 label; Neo virtual wheel, not rider's 700×33 outdoor tyre). Settings → **Wheel circumference** overrides it for trainer speed and distance. HUD km are unchanged. |
| No long-ride distance integral test | Tests check monotonicity and lap wrap, not that `distance_m` equals ∫ speed·dt over many minutes. |
| Trace vs moving time | FIT moving time uses 0.5 m/s and 5 s gaps; trace logs every tick including `ready` — compare like with like. |

## How to resolve the gaps

### Define the contract (recommended)

Treat **game km and km/h as virtual-road quantities** from power, grade on
the course, and the force balance. **Trainer wheel speed is diagnostic.** Do
not drive the HUD odometer from flywheel RPM while grade simulation is on.
Product copy and verification should say that explicitly.

### Software checks (no bike)

| Step | Action |
| --- | --- |
| Equilibrium | Already in `physics` tests; keep aligned with [course.md](course.md) settled speeds. |
| Distance integral | Add a unit test: long constant-power ride on a flat fixture; final `distance_m` within tolerance of the sum of substep `speed_mps * h` inside [`Ride::step`](../crates/pp-course/src/ride.rs) (tight check). |
| Trace replay | Approximate only: `ride.csv` has one row per tick and `game_speed_kph` is speed **after** that tick, while integration may use several substeps ≤ 0.05 s. A spreadsheet Σ (`game_speed_kph / 3.6 * dt_s`) is a sanity check, not an exact reconstruction. |
| Lap length | One lap at constant speed: `distance_m` delta ≈ `Course::length_m` (3D). |
| Centreline | `./x course-check` and centreline length tests stay the gate for route edits. |

These are guidance for a later slice; none are required to play the game today.

## Next steps

1. **Keep the contract:** game km and km/h stay virtual-road quantities. Do not
   drive the HUD from trainer wheel speed.
2. **CSC circumference:** confirming rides are done (`20261226-104313`,
   `20261226-120418`). **Do not change 2.105 m** or physics from the ~10–12%
   trainer-vs-game diagnostic gap.
3. **Standing-start:** capture done on this setup; **0.5 m/s** floor and Tacx
   cadence merge landed ([course.md](course.md), [bluetooth.md](bluetooth.md)).
   Neo launch feel **confirmed on the bike by feel** (no new trace for
   confirmation).
4. **Outdoor-equivalent CdA/Crr** remains a product choice, not a silent tweak.
5. **Software integral unit test** (long flat ∫ speed·dt) remains optional.
6. **Re-check only after a change:** [Re-check](#re-check-after-a-link-or-physics-change) below.

### Re-check after a link or physics change

When something in the trainer link or force balance changes, capture a fresh
trace:

1. `./x play --trace`.
2. **Tuning Loop** (true 0% grade, arcade off on that course). Note **trainer difficulty** in
   your log: run once at **100%** and optionally once at **50%** as separate
   rides — do not mix them in one analysis.
3. Warm up, then **steady pedalling** for several minutes (constant effort,
   not standing starts).
4. End ride so `ride.csv` flushes and a FIT file is written.

Inspect `target/traces/<stamp>/ride.csv`. Use rows with **`phase=riding`**
only (ignore `ready`).

| Column | Use |
| --- | --- |
| `game_speed_kph` | Model speed after that tick |
| `trainer_speed_kph` | Wheel/flywheel report (may be empty on sim) |
| `trainer_distance_m` | Trainer wheel odometer from CSC when present (may be empty on sim or before wheel capture) |
| `distance_m` | Game odometer |
| `dt_s` | Frame duration |
| `grade_pct` / `grade_sent_pct` | Road vs commanded trainer grade |

**Internal consistency (pass criteria):** on a steady flat segment,
`distance_m` at the end minus start should be **close to** Σ (`game_speed_kph
/ 3.6 * dt_s`) over `phase=riding` rows. That sum is **approximate** because
each CSV row is one frame, `game_speed_kph` is end-of-tick speed, and physics
may split the frame into substeps of at most **0.05 s**. Treat large drift as
a bug; small drift from rounding is normal. A later **unit test** summing
substep `speed * h` is the tight check. Average `game_speed_kph` should match
the force balance for your power and mass.

**Trainer speed and distance (observe only):** record mean and spread of
(`trainer_speed_kph` − `game_speed_kph`) on a steady flat segment. Compare
`trainer_distance_m` delta to `distance_m` delta over the same segment (expect
~10–12% low on Neo traces at default 2.105 m). Do **not** require equality with game speed,
especially at 50% difficulty on hills. FIT total distance and HUD km should
match the same game odometer.

Join [`ble.csv`](bluetooth.md) when investigating **latency** at standing starts; that is
separate from steady-state distance. [`ride.csv`](session.md) column definitions
are in [session.md](session.md).

### Standing-start re-check

After a link or low-speed physics change, ride about three minutes:

1. `./x play --trace`, pair the trainer, **Tuning Loop** at 0% grade, arcade off
   on that course.
2. **Three standing starts:** hold still at 0 W for **5 s**, hard start **10 s**,
   coast to a stop; repeat twice.
3. **~45–60 s** of steady pedalling, then end ride so `ride.csv` and `ble.csv`
   flush.

In `ble.csv`, compare CPS vs FE-C page 25 power and page 16 wheel speed at
foot-down. In `ride.csv`, check `sample_age_ms`, `power_w`, `trainer_speed_kph`,
`game_speed_kph`, and acceleration in the first ~**3 s** of each start.

### If outdoor-equivalent speed is the goal

That is a **product choice**, not a silent bug fix:

- Set rider and bike mass in settings to match the rider.
- Expose or calibrate **CdA and Crr** (settings or a measurement protocol).
- Compare the same wattage on a known outdoor grade and accept residual
  error from the indoor model.

### What not to do

Do **not** set `distance_m` or HUD speed from `TrainerSample::speed_kph`
while the session commands grade to the trainer. That would couple two
independent simulations and break FIT and multiplayer distance semantics.

## Where the code lives

| Piece | Location |
| --- | --- |
| Units, `Telemetry`, `TrainerSample`, `RiderProfile` | [`crates/pp-core/src/lib.rs`](../crates/pp-core/src/lib.rs) |
| Centreline length, 3D vs horizontal | [`crates/pp-course/src/centerline.rs`](../crates/pp-course/src/centerline.rs) |
| Course queries along 3D m | [`crates/pp-course/src/course.rs`](../crates/pp-course/src/course.rs) |
| Force balance | [`crates/pp-course/src/physics.rs`](../crates/pp-course/src/physics.rs) |
| Integration, lap wrap, caps | [`crates/pp-course/src/ride.rs`](../crates/pp-course/src/ride.rs) |
| Frame loop → `Session::tick` | [`crates/pp-godot/src/game/session.rs`](../crates/pp-godot/src/game/session.rs) (`integrate_ride`) |
| Ride tick, draft, trace, FIT push | [`crates/pp-session/src/session_tick.rs`](../crates/pp-session/src/session_tick.rs) |
| Mass from settings, trainer difficulty | [`crates/pp-session/src/settings.rs`](../crates/pp-session/src/settings.rs) |
| FIT sample push | [`crates/pp-session/src/session_tick.rs`](../crates/pp-session/src/session_tick.rs) (`record_sample`) |
| HUD formatting | [`crates/pp-view/src/hud.rs`](../crates/pp-view/src/hud.rs), [`format.rs`](../crates/pp-view/src/format.rs) |
| Trainer speed decode | [`crates/pp-trainer/src/session.rs`](../crates/pp-trainer/src/session.rs) |
| CSC wheel codec | [`crates/pp-ftms/src/csc.rs`](../crates/pp-ftms/src/csc.rs) |
| CSC wheel capture | [`crates/pp-trainer/src/session.rs`](../crates/pp-trainer/src/session.rs) (`on_csc`) |
| Ride trace CSV | [`crates/pp-session/src/trace.rs`](../crates/pp-session/src/trace.rs) |