# Coaching

Coaching personalizes pacing, sprinting, heart-rate zones, and structured training from the rider's own rides. It does not draw, open Bluetooth, or call a cloud API. The session owns physiology state and the ride clock. The view owns strings and layout numbers. Godot paints the result.

FTP alone is not enough to prescribe intervals. Two riders with the same 220 W FTP can have very different 5 s and 15 s sprint power, 1–5 min VO2 capacity, anaerobic repeatability, and heart-rate ranges. The goal is to adapt workouts and in-ride feedback to that individual curve automatically, using files beside `settings.toml`, with no account and no external sports-science service.

What ships today versus what is still open is in [Implementation status](#implementation-status) and [Crate ownership and phased rollout](#crate-ownership-and-phased-rollout).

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

Fitted CP and W′ are derived from the stored peaks whenever the profile loads or the ride snapshot refreshes; only the peak curve is persisted.

### Rider phenotype

A lightweight tag describes how targets should scale for anaerobic work. It is derived from ratios to CP:

| Tag | Typical ratios |
| --- | --- |
| Sprinter | High `peak_5s / CP`, high `peak_15s / CP` |
| Puncher | High `peak_1m / CP`, moderate sprint |
| All-rounder | Balanced 5 s, 1 min, and 20 min vs CP |
| Climber / Diesel | High `peak_20m / CP` or `peak_60m / CP` relative to sprint |

When a structured workout starts, `personalize_workout` in `pp-workout` already scales hard intervals and sprints from `peak_5s`, `peak_1m`, and related peaks. Threshold and sweet-spot blocks stay on FTP fractions.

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

The ride summary can offer a one-click FTP update into `settings.toml`. The prompt is opt-in; nothing writes FTP without confirmation. Unsaved virtual rides (keyboard / fake trainer without `--track-simulated`) never show that row; breakthrough peaks from those rides are not merged into `coach.toml` either.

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

FTP stays a power number. Heart rate does not rewrite FTP, suggested FTP, or the ramp-test estimate. The strap reports how hard the ride was: average and max heart rate, time in each HR zone, decoupling, and efficiency factor.

Time in zone is counted from strap samples on the ride clock. Seconds land in Z1–Z5 using the same priority as the live table: LTHR, then Karvonen from resting and max, then percent of max HR. When those anchors are missing, a clean 5 s strap peak from this ride or a stored observed peak may open the max-HR table. Age is not an input, and `220 − age` is never used. If the strap was absent, too brief, or no zone table can be built, zone time stays empty.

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

Decoupling is computed at ride end, stored on the matching `recent_rides` entry when the ride persists, and shown on the ride summary when the effort qualifies. It does not alter physics.

## Recent rides and training trends

Each finished ride appends one entry to `recent_rides` in `coach.toml`. The vector is chronological (oldest first) and capped at **20** rides. Every entry carries the finish date, course name, moving time, distance, ascent, average and max power, optional strap average and max heart rate, optional time in HR zones, optional estimated **TSS**, optional **EF** (average power divided by average heart rate when both are usable), decoupling on long steady efforts, and per-ride peak snapshots used to refresh the lifetime curve.

After a strap ride, the ride summary keeps **Avg heart rate** and **Max heart rate** and adds **HR time in zone**. **Trends** recent-ride lines show average and max heart rate when both were logged, and **Last HR zones** when the latest strap ride stored zone time. **Metrics** Physiology shows the same last-ride zone time. Rides without a strap omit those heart-rate lines.

`compute_trends` in `pp-session` walks the last rides and compares the recent half-window to the one before it on average power, TSS, EF, and heart rate. The result is a [`TrendDirection`](../crates/pp-session/src/coach.rs) (`Building`, `Steady`, `Easing`, or `NeedMoreRides`), a one-line headline, and rolling volume totals. `Session::coach_snapshot()` exposes that summary together with `recent_rides` for the title **Trends** screen and the bar chart in `pp-godot`.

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

- Lifetime peak curve and optional observed max heart rate
- Active plan id and completed session indices for that plan
- `recent_rides` (chronological, capped), including optional per-ride average and max heart rate, HR zone seconds, **TSS**, **EF**, and decoupling

Plan start dates, session timestamps, and weekly time-in-zone rollups are not persisted yet. Per-ride zone time lives on each `recent_rides` entry. TSS and trend headlines are computed from `recent_rides` when the **Trends** screen loads. Corrupt or missing `coach.toml` loads an empty profile; peaks and plans rebuild from rides.

### In-game Training Plans picker

The title **Workout** row opens the same list from the pause menu. Order: **Free ride**, built-in **Plan · …** rows (for example `base-builder`, `alpine-climber`, `ftp-booster`, `sprint-punch`), **Leave training plan** when a plan is active, then every built-in and imported workout.

| Row detail (inactive plan) | `4 wk · {n} rides` |
| Row detail (active plan) | `Active · Wk {w} ({done}/{total}) · {focus}` or `Active · Complete ({total}/{total})` |
| Accept a plan | Sets the active plan, queues the next scheduled workout for the ride, and shows a toast |
| Leave training plan | Clears the active plan id (toast: *Training plan cleared*) |

When the selected workout matches the plan’s next session, the title row reads `{Plan name} · Wk {w} ({session}/{total})` instead of the workout name alone.

### In-ride cues

While a structured workout runs (`WorkoutRun` in the session, same ERG path as today):

- **Step ending soon** *(live)*: when more than five seconds remain in a step, `WorkoutRun` emits `StepEndingSoon` once at the five-second mark. The HUD shows a short toast (`{n} s left in this step`), and the coach announcer can play a **workout_soon** line when voice is enabled ([`voice.md`](voice.md)). Per-second 5–4–3–2–1 sfx ticks are not wired yet.
- **Zone hints** *(open)*: power and HR zone tags already colour the console from live telemetry; extra cadence or zone copy when a step's `textevent` is empty is not implemented.
- **W′ matchbook on the console** *(live)*: when measured power is present and W′ balance has dropped below **96%** of capacity, the ride console draws a compact bar and `W′ {n}%` label beside the power column (green ≥ 50%, amber 25–49%, red below 25%). Hidden during calm Z1–Z3 cruising at full capacity.
- **Climb pacing from W′** *(open)*: grade-aware console hints when W′ balance is low are not implemented yet (segment and grade voice cues are separate; see [`voice.md`](voice.md)).

Cues are suggestions only. They never change ERG target watts except through the workout plan the rider already selected.

Spoken encouragement (coach announcer, baked clips, Off / Male / Male reduced / Female / Female reduced) is separate from console and HUD copy; see [voice.md](voice.md). Workout steps can speak a short hard, easy, or finish line from [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json). Workout `textevent` strings stay on the console.

## Implementation status

**Live today**

- Phase 1 physiology: HR anchors on `Settings`, `heart_zone` on the console, peak curve in `coach.toml`, live CP/W′ and phenotype on Metrics, decoupling on the ride summary when the effort qualifies. A strap ride leaves average HR, max HR, and zone time on the summary and the ride log.
- Structured training: four built-in `TrainingPlan` calendars, **Workout** picker rows, active-plan progress, auto-select of the next session workout when a plan is accepted, plan-aware **Workout** subtitle when that session is selected, session completion when the planned workout finishes.
- Breakthrough FTP: ride summary extra row **Use {n} W as FTP** after a strong 20-minute peak or ramp-test result (opt-in via `AcceptFtp`).
- Live W′ matchbook on the ride console; `personalize_workout` when a structured workout starts.
- Title **Trends** screen: `compute_trends` headline, chart, and recent-ride log (includes TSS, EF, average and max heart rate, and last-ride HR zone time when logged).

**Still open**

- A dedicated title row named **Today's workout** (today the plan context lives on the existing **Workout** row subtitle only).
- Per-second interval countdown sfx before hard steps; coaching zone-hint copy when `textevent` is empty.
- Climb pacing console hints tied to grade and W′ balance.
- Persisted plan start date, session timestamps, and weekly time-in-zone rollups on Metrics.

## Crate ownership and phased rollout

| Phase | Scope | Code home |
| --- | --- | --- |
| **1 — Physiology and zones** *(implemented)* | HR zone fields on `Settings`; `heart_zone` beside `power_zone`; peak curve in `coach.toml`; live CP/W′ fit; live HR zone colour on the console; Metrics physiology summary (phenotype, CP, W′, peaks) | `pp-workout/src/plan.rs`; `pp-session/src/{settings,zones,coach,group,session}.rs`; `pp-view/src/{console,shell,menu}.rs`; `pp-godot/src/{hud,menu,game}.rs` |
| **2 — Training plans and live cues** *(mostly implemented)* | Built-in `TrainingPlan` calendars; **Workout** picker and plan-aware subtitle; `StepEndingSoon` toast and optional **workout_soon** voice; opt-in FTP on summary. **Open:** **Today's workout** title row; 5–4–3–2–1 interval sfx; empty-`textevent` zone hints | `pp-workout/src/plan.rs`; `pp-session` plan hooks in `coach.rs` and `session_play.rs`; `pp-view/src/shell/` and `extras.rs`; `pp-godot/src/game/shell.rs` |
| **3 — Live pacing and adaptive workouts** *(partial)* | W′ matchbook on the console; `personalize_workout` from the peak curve; **Trends** load and physiology trends from `recent_rides`. **Open:** climb pacing hints from grade + W′; weekly time-in-zone rollups | `pp-session/src/coach.rs`; `pp-view/src/console.rs` and `shell/rows.rs`; `pp-workout/src/plan.rs` (`personalize_workout`) |

`pp-workout` stays free of Godot and Bluetooth. `pp-session` does not depend on `pp-godot`. Coaching state loads and saves on the same background pattern as `settings.toml` and `records.toml`: the frame loop only reads atomics and snapshots filled on tick.

### Files beside settings

| File | Written by |
| --- | --- |
| `settings.toml` | `settings.rs` — includes `ftp_w` and optional HR anchors |
| `coach.toml` | `coach.rs` — peaks, observed max HR, active plan id, completed session indices, `recent_rides` (capped log with optional average and max heart rate, HR zone seconds, TSS, EF, decoupling) |
| `workouts/*.zwo` | Player — unchanged import path |

### Testing

Unit tests cover CP/W′ fit, W′ integration with known power streams, HR zone priority, and decoupling math with fixed averages. Integration tests use `--fake-trainer` and optional simulated HR. No test opens the network or BlueZ (`AGENTS.md` rule 4).

When a phase lands, update this doc and the matching row in `AGENTS.md` under **Where to change it**.