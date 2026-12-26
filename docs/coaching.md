# Coaching

Coaching personalizes pacing, sprinting, heart-rate zones, and structured training from the rider's own rides. It does not draw, open Bluetooth, or call a cloud API. The session owns physiology state and the ride clock. The view owns strings and layout numbers. Godot paints the result.

FTP alone is not enough to prescribe intervals. Two riders with the same 220 W FTP can have very different 5 s and 15 s sprint power, 1–5 min VO2 capacity, anaerobic repeatability, and heart-rate ranges. The goal is to adapt workouts and in-ride feedback to that individual curve automatically, using files beside `settings.toml`, with no account and no external sports-science service.

What ships when is in [Crate ownership and phased rollout](#crate-ownership-and-phased-rollout). Symbols named below that are not in the tree yet are the planned home in the crate listed there.

## Why FTP alone is not enough

Workouts in `pp-workout` express targets as fractions of FTP (`docs/workouts.md`). That is a useful default for threshold and sweet-spot blocks. It is a poor universal scale for sprints, repeated anaerobic work, and climb pacing when the rider's power–duration curve is unknown.

| Rider type | Same FTP | What differs |
| --- | --- | --- |
| Diesel climber | 220 W | High 20–60 min relative to 5 s; narrow HR range near threshold |
| Sprinter | 220 W | High 5 s / 15 s / 1 min; limited repeatability above CP |
| Puncher | 220 W | Strong 1–5 min; moderate sprint; usable W′ balance on rolling roads |

Coaching adds an **individual power–duration profile**, **live W′ balance** for pacing feedback, **personalized heart-rate zones**, and **multi-week plans** built on the existing workout library. Rider watts and physics are never faked; cues and targets read from real telemetry.

## Individual power–duration profile (CP + W′)

### Peak-power curve

The session maintains a rolling peak-power curve at standard durations:

| Duration | Use |
| --- | --- |
| 5 s | Sprint phenotype, micro-burst scaling |
| 15 s | Short sprint repeats |
| 1 min | VO2 punch, puncher tag |
| 5 min | VO2 capacity, CP fit input |
| 20 min | FTP breakthrough estimate (`0.95 × peak_20m`) |
| 60 min | Endurance phenotype |

Peaks are stored in `coach.toml` next to `settings.toml` (same directory as `rides/`, `records.toml`, and `workouts/`). On first run the curve is seeded from `Settings.ftp_w`: empty slots use conservative multiples of FTP until real efforts overwrite them. Untracked simulated rides do not merge new peaks, append to the ride log, or raise observed max heart rate; live W′ and HUD coaching during the ride still tick. See [`session.md`](session.md).

### Critical Power and W′

**Critical Power (CP)** and **anaerobic work capacity (W′, kJ)** come from the two-parameter hyperbolic model:

```text
P(t) = CP + W′ / t
```

`t` is duration in seconds; `P(t)` is the sustainable power for that duration. In practice the fit uses the best peaks in the **3–5 min** and **15–20 min** windows when both exist. Until there is enough history:

- `CP ≈ 0.95 × ftp_w`
- `W′ ≈ 15–20 kJ` (clamped by rider mass when weight is known)

The fitted CP and W′ are written back to `coach.toml` whenever a new peak improves the curve or the fit stability checks pass.

### Rider phenotype

A lightweight tag describes how targets should scale for anaerobic work. It is derived from ratios to CP:

| Tag | Typical ratios |
| --- | --- |
| Sprinter | High `peak_5s / CP`, high `peak_15s / CP` |
| Puncher | High `peak_1m / CP`, moderate sprint |
| All-rounder | Balanced 5 s, 1 min, and 20 min vs CP |
| Climber / Diesel | High `peak_20m / CP` or `peak_60m / CP` relative to sprint |

Workout steps that today use a fixed `% FTP` for sprints or 30/30s (see built-ins in `docs/workouts.md`) can instead use `peak_5s`, `peak_1m`, and phenotype when Phase 3 is live. Threshold and sweet-spot blocks stay on FTP fractions.

### Live W′ balance

W′ balance is the pacing "matchbook" above CP. It does not change simulated watts or grade.

**Depletion** (when `P > CP`):

```text
dW′/dt = -(P - CP)     (joules per second; W′ stored in kJ)
```

**Recovery** (when `P < CP`), using Skiba's time constant in seconds:

```text
τ = 546 × exp(-0.01 × (CP - P)) + 316
W′(t) → W′_max  with exponential approach, time constant τ
```

The session updates balance each tick from measured power. `pp-view` turns the fraction `W′ / W′_max` into console and HUD strings (for example "Pace steady — matchbook at 40%" or "Save your sprint"). Physics in `pp-course` is unchanged.

### Breakthrough detection

After efforts that matter for the curve, coaching compares new peaks to stored values:

- New **20 min** peak → suggested FTP update at `0.95 × peak_20m`
- Completed **ramp test** workout → existing 75 % rule from `pp-workout` (`docs/workouts.md`)
- Any duration **personal record** on the peak curve

The ride summary can offer a one-click FTP update into `settings.toml`. The prompt is opt-in; nothing writes FTP without confirmation.

## Personalized heart-rate zones and cardiac drift

Power zones stay in `pp_session::power_zone` (`crates/pp-session/src/zones.rs`). Heart-rate zones are separate: five Coggan-style bands for the HUD and dashboard.

### Do not use 220 − age alone

`220 − age` can be ±15–20 bpm wrong for an individual. Coaching prefers measured or user-entered anchors.

### Settings fields

Optional fields on `Settings` (written in `settings.toml`):

| Field | Meaning |
| --- | --- |
| `resting_hr_bpm` | Resting heart rate |
| `max_hr_bpm` | Observed or entered maximum |
| `lthr_bpm` | Lactate threshold heart rate |

All are optional. Zero or missing means that method is skipped.

### Zone computation priority

Five zones: **Z1 Recovery**, **Z2 Aerobic / Endurance**, **Z3 Tempo**, **Z4 Threshold**, **Z5 VO2 / Max**.

1. **LTHR (Friel / Coggan)** when `lthr_bpm > 0`:

   | Zone | % of LTHR |
   | --- | --- |
   | Z1 | &lt; 81 % |
   | Z2 | 81–89 % |
   | Z3 | 90–93 % |
   | Z4 | 94–99 % |
   | Z5 | ≥ 100 % |

2. **Karvonen (heart-rate reserve)** when `resting_hr_bpm > 0` and `max_hr_bpm > resting_hr_bpm`:

   ```text
   HR_zone = resting + frac × (max - resting)
   ```

   `frac` at zone floors: 50 %, 60 %, 70 %, 80 %, 90 % HRR for Z1–Z5.

3. **Percent of max HR** when only `max_hr_bpm` is set, or when no fields are set and a **clean 5 s sustained peak** from the HR strap is observed during rides (stored back into settings when the rider confirms).

`pp-session` computes the active table once per settings load. `pp-view` formats zone names and colours for the console and Metrics profile. `pp-cast` can mirror HR zone on the companion dashboard when HR is present.

### Aerobic decoupling (Pa:Hr)

For steady efforts **≥ 30 min** with both power and HR from the strap:

```text
Pa:Hr_first  = avg_power_first_half / avg_hr_first_half
Pa:Hr_second = avg_power_second_half / avg_hr_second_half
decoupling   = (Pa:Hr_second - Pa:Hr_first) / Pa:Hr_first
```

| Decoupling | Reading |
| --- | --- |
| &lt; 5 % | Strong aerobic endurance at that intensity |
| &gt; 8 % | Fatigue, heat, dehydration, or intensity above aerobic base |

Decoupling is computed at ride end and stored in `coach.toml` rollups for Metrics. It does not alter physics.

## Recent rides and training trends

Each finished ride appends one entry to `recent_rides` in `coach.toml`. The vector is chronological (oldest first) and capped at **20** rides. Every entry carries the finish date, course name, moving time, distance, ascent, average and max power, optional strap heart rate, optional estimated **TSS**, optional **EF** (average power divided by average heart rate when both are usable), decoupling on long steady efforts, and per-ride peak snapshots used to refresh the lifetime curve.

`compute_trends` in `pp-session` walks the last rides and compares the recent half-window to the one before it on average power, TSS, EF, and heart rate. The result is a [`TrendDirection`](crates/pp-session/src/coach.rs) (`Building`, `Steady`, `Easing`, or `NeedMoreRides`), a one-line headline, and rolling volume totals. `Session::coach_snapshot()` exposes that summary together with `recent_rides` for the title **Trends** screen and the bar chart in `pp-godot`.

## Multi-week training plans and live coaching cues

Plans sit on top of `pp-workout`: built-in workouts plus `.zwo` files from the `workouts/` folder (`docs/workouts.md`). A plan is a sequence of scheduled sessions, not a new workout format.

### Initial 4-week plans

Each plan assumes **3–4 rides per week**: three build weeks and one recovery taper week. Session ids point at built-in workout ids or imported `.zwo` ids.

| Plan id | Focus |
| --- | --- |
| `base-builder-4` | Aerobic endurance, tempo, decoupling check rides |
| `alpine-climber-4` | Sweet spot, threshold, climb pyramid |
| `ftp-booster-4` | Ramp test → sweet spot / over-unders / threshold → re-test |
| `sprint-punch-4` | 30/30s, micro-bursts, sprints scaled to `peak_5s` and `peak_1m` |

`pp-workout/src/plan.rs` owns the calendar: which workout runs on which day, and how taper reduces TSS in week 4.

### Persistence

`coach.toml` holds:

- Active plan id and start date
- Completed session ids and timestamps
- Weekly **TSS** and **time-in-zone** rollups (power zones from FTP; HR zones when configured)

Corrupt or missing `coach.toml` loads an empty profile; peaks and plans rebuild from rides.

### In-game Training Plans picker

The title **Workout** row opens the same list from the pause menu. Order: **Free ride**, built-in **Plan · …** rows (for example `base-builder`, `alpine-climber`, `ftp-booster`, `sprint-punch`), **Leave training plan** when a plan is active, then every built-in and imported workout.

| Row detail (inactive plan) | `4 wk · {n} rides` |
| Row detail (active plan) | `Active · Wk {w} ({done}/{total}) · {focus}` or `Active · Complete ({total}/{total})` |
| Accept a plan | Sets the active plan, queues the next scheduled workout for the ride, and shows a toast |
| Leave training plan | Clears the active plan id (toast: *Training plan cleared*) |

When the selected workout matches the plan’s next session, the title row reads `{Plan name} · Wk {w} ({session}/{total})` instead of the workout name alone.

### In-ride cues

While a structured workout runs (`WorkoutRun` in the session, same ERG path as today):

- **Interval countdown**: audio ticks at 5, 4, 3, 2, 1 s before hard steps (existing sfx bus; levels in `docs/sound.md`)
- **Zone hints**: cadence, power zone, and HR zone strings when the step's `textevent` cues are empty and coaching has a better individual target
- **W′ matchbook on the console**: when measured power is present and W′ balance has dropped below **96%** of capacity, the ride console draws a compact bar and `W′ {n}%` label beside the power column (green ≥ 50%, amber 25–49%, red below 25%). Hidden during calm Z1–Z3 cruising at full capacity.
- **Climb pacing**: when grade and W′ balance imply unsustainable power, a short console hint (additional copy in Phase 3)

Cues are suggestions only. They never change ERG target watts except through the workout plan the rider already selected.

Spoken encouragement (coach announcer, baked clips, Off / Male / Male reduced / Female / Female reduced) is separate from console and HUD copy; see [voice.md](voice.md). Workout steps can speak a short hard, easy, or finish line from [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json). Workout `textevent` strings stay on the console.

## Crate ownership and phased rollout

| Phase | Scope | Code home |
| --- | --- | --- |
| **1 — Physiology and zones** *(implemented)* | HR zone fields on `Settings`; `heart_zone` beside `power_zone`; peak curve + CP/W′ in `coach.toml`; live HR zone colour on the console; Metrics profile summary (phenotype, CP, W′, peaks) | `pp-workout/src/plan.rs`; `pp-session/src/{settings,zones,coach,group,session}.rs`; `pp-view/src/{console,shell,menu}.rs`; `pp-godot/src/{hud,menu,game}.rs` |
| **2 — Training plans and live cues** | `TrainingPlan` and built-in calendars; title row **Today's workout**; interval countdown cues; opt-in FTP breakthrough on summary | `pp-workout/src/plan.rs`, `pp-session` plan runner hook in `group.rs`, `pp-view/src/shell/`, `pp-view/src/extras.rs`, Godot title and summary |
| **3 — Live pacing and adaptive workouts** | W′ balance gauge on climbs and sprints; sprint and anaerobic step scaling from the peak curve; weekly TSS and time-in-zone trends on Metrics | `pp-session/src/coach.rs`, `pp-view/src/hud.rs` and `console.rs`, `pp-workout` intensity helpers |

`pp-workout` stays free of Godot and Bluetooth. `pp-session` does not depend on `pp-godot`. Coaching state loads and saves on the same background pattern as `settings.toml` and `records.toml`: the frame loop only reads atomics and snapshots filled on tick.

### Files beside settings

| File | Written by |
| --- | --- |
| `settings.toml` | `settings.rs` — includes `ftp_w` and optional HR anchors |
| `coach.toml` | `coach.rs` — peaks, CP, W′, W′ balance snapshot, plan state, decoupling rollups, `recent_rides` (last 20) and trend aggregates |
| `workouts/*.zwo` | Player — unchanged import path |

### Testing

Unit tests cover CP/W′ fit, W′ integration with known power streams, HR zone priority, and decoupling math with fixed averages. Integration tests use `--fake-trainer` and optional simulated HR. No test opens the network or BlueZ (`AGENTS.md` rule 4).

When a phase lands, update this doc and the matching row in `AGENTS.md` under **Where to change it**.