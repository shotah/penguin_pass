# Bot cast

Built in [`pp-bots`](../crates/pp-bots). The road behaviour is documented
in [bots.md](bots.md).

The same twelve riders appear on every course. A name is tied to a
body, a kit, and a way of riding. Count 4 is the first four. Count 8,
the default, is the first eight. Count 12 is the whole cast. The menu
already offers 0, 4, 8, and 12.

## Why the field changes

Today four pace riders hold a fixed watts per kilogram, and four
company riders scale the player's smoothed power. Company riders who
drift away are deleted and replaced under the next name in a list of
24. The same effort wears a different name on a different course. That
rotation is what makes the road feel more crowded than four people.

A pinned name cannot be recycled. Linnea is the rider who fades on
hills on every course, or she is nobody. The cast is the whole field.
Riders keep their relative watts for the ride; a pack `power_scale`
may shift the whole table up or down without changing who climbs or
surges. Nobody is removed, and nobody new is introduced. The player
meets them because they are spread around the lap and they ride at
their own speed.

On Penguin Pass, eight riders start about 600 m apart, twelve
about 400 m apart. At a steady 35 km/h the first meeting is half a
minute up the road, and the opening is quieter than today's company
pack. Riders of similar speed then stay together. Riders of different
speed meet once a lap. That is the "there goes Signe again" ride.
Gluing them to the player's watts would hide the personalities.

## What each rider carries

One const roster in `pp-bots`, read when the peloton is built. The
same row fills the same `Rider` the bike step already integrates.
Draft, lane easing, and the two-bike-length gap stay as they are.

| Field | Meaning |
| --- | --- |
| `name` | The floating tag. Stable for the life of the game. |
| `preset` | Tier-1 id: `nils`, `sigrid`, `henrik`, `maya`, or `tomas`. With **Bot riders: All**, indices 2, 5, 7, 9, and 11 use `penguin`, `goblin`, `orc`, `yeti`, and `cyber` instead. |
| `kit` | `default`, `kit-sunrise`, `kit-glacier`, `kit-kom-dots`, `kit-fuchsia`, `kit-lime`, `kit-plum`, `kit-pear`, `kit-cobalt`, `kit-mint`, `kit-rose`, or `kit-olive`. |
| `bike` | Cosmetic frame id: `all-rounder`, `aero`, `gravel`, `classic-steel`, or `tt`. Physics and bot watts are unchanged. |
| `mass_kg` | Body mass. The bike is still 9 kg. Drag area still moves a little with mass, around 0.32 m². |
| `flat_wkg` | Watts per kilogram at pack scale `1.0`. The tag shows the scaled value after `power_scale`. |
| `climb_bias` | Fraction of power added at an 8% grade. Negative fades. Uphill only. |
| `surge` | Half-amplitude of the slow power wave, as a fraction of power. Zero holds steady. |
| `pass` | `patient`, `early`, or `cutting`. |
| `home_slot` | Paved slot they return to. `0` is the left edge, `7` the right edge. Slot `8`, the gravel, stays empty. |

Power, before the 900 W cap:

```text
uphill = clamp(grade_pct / 8, 0, 1)
wave   = 1 + surge * sin(phase)     # the wave already in rider.rs
watts  = mass_kg * flat_wkg * (1 + climb_bias * uphill) * wave
```

The table below is authored at `power_scale` `1.0`. A later session setting
may multiply every rider's flat watts by another scale; relative personalities
stay the same.

A descent does not change the chosen watts. The bike model already
speeds them up. `flat_wkg` is what `BotState.pace_wkg` publishes, so
the existing tag keeps reading `3.6 W/kg — Signe` inside 55 m.
Instantaneous `power_w` moves with the grade and the wave.

The wave period stays personal, about a minute to two, so two riders
do not surge on the same beat. The seed sets the phase and a start
jitter of about ±12 m. It does not pick the name, the kit, or the
watts. Two seeds still ride differently. The cast does not.

Standing already keys off a wave peak on a grade. A rider with a real
`surge` stands on that existing rule. A rider with `surge` at zero
stands only on a steep pitch.

## The twelve

Speeds are the no-draft equilibrium from the force balance in
[course.md](course.md), for this mass, drag, and the watts at that
grade. A wheel nearby makes the flat faster. The climb barely cares
about draft. Confirm the watts with a test that reads `power_w` on a
0% grade and on an 8% grade. If a speed here is wrong, fix this table
in the same change.

The first four are the contrast, and they are who count 4 puts on the
road.

| | Who | Body | Flat | 8% climb | Pass | Look |
| --- | --- | --- | --- | --- | --- | --- |
| Signe | Climber. With the group on the flat, gone once the road tips up. | sigrid, kom-dots, classic-steel, 58 kg, 3.6 W/kg, bias +0.30, surge 0.02, slot 3 | 209 W, 35.9 km/h | 272 W, 16.6 km/h | patient | |
| Lars | Diesel. Motors on the flat, fades as soon as it steepens. | nils, sunrise, aero, 92 kg, 3.3 W/kg, bias −0.25, surge 0.02, slot 5 | 304 W, 38.8 km/h | 228 W, 9.7 km/h | early | |
| Linnea | Cannot climb. Near a moderate rider on the flat, then she falls apart. | maya, default, gravel, 70 kg, 2.6 W/kg, bias −0.40, surge 0.03, slot 6 | 182 W, 33.4 km/h | 109 W, 6.0 km/h | patient | |
| Otto | Steady. The reference person. | tomas, glacier, all-rounder, 76 kg, 2.8 W/kg, bias 0, surge 0, slot 4 | 213 W, 35.0 km/h | 213 W, 10.7 km/h | patient | |

A default rider at 200 W holds 34.2 km/h on the flat and 10.2 km/h at
250 W on 8%. Signe is a little quicker than that 200 W rider on the
flat and much quicker on the wall. Lars is faster than a 250 W rider
on the flat and slower than a 200 W rider on the wall. Linnea at 6 km/h
on 8% is the one the player watches go backwards up the pitch.

Count 8 adds the manners.

| | Who | Body | Flat | 8% climb | Pass |
| --- | --- | --- | --- | --- | --- |
| Freya | Puncher. A slow wave of ±14%, and she stands when it peaks on a grade. | sigrid, sunrise, aero, 64 kg, 3.2 W/kg, bias +0.10, surge 0.14, slot 2 | 205 W, 35.3 km/h | 225 W, 13.0 km/h | early |
| Hugo | Sits near the player's pace, then takes the line on the way past. | nils, default, tt, 80 kg, 2.5 W/kg, bias −0.05, surge 0.02, slot 5 | 200 W, 33.9 km/h | 190 W, 9.2 km/h | cutting |
| Ingrid | Quietly fast everywhere, a little better uphill. | henrik, fuchsia, all-rounder, 68 kg, 3.4 W/kg, bias +0.08, surge 0.02, slot 3 | 231 W, 36.6 km/h | 250 W, 13.6 km/h | patient |
| Peder | Heavy. Holds the flat with Otto, then walks the steep ones. | henrik, kom-dots, gravel, 98 kg, 2.4 W/kg, bias −0.20, surge 0.02, slot 7 | 235 W, 34.9 km/h | 188 W, 7.6 km/h | patient |

Count 12 fills the lap.

| | Who | Body | Flat | 8% climb | Pass |
| --- | --- | --- | --- | --- | --- |
| Astrid | Pure climber. Dropped on the flat, then she rides away with Signe. | sigrid, glacier, classic-steel, 52 kg, 3.2 W/kg, bias +0.45, surge 0.02, slot 2 | 166 W, 33.5 km/h | 241 W, 16.2 km/h | patient |
| Jonas | Attacker. Fastest on the flat, comes past in a wave, caught on the climb. | nils, plum, aero, 86 kg, 3.7 W/kg, bias −0.32, surge 0.10, slot 4 | 318 W, 39.9 km/h | 216 W, 9.8 km/h | early |
| Hanna | Smooth tempo. No wave. | maya, lime, all-rounder, 73 kg, 3.1 W/kg, bias +0.04, surge 0, slot 6 | 226 W, 36.0 km/h | 235 W, 12.2 km/h | patient |
| Leif | Moves across early and sits in the slot next to the player. | tomas, cobalt, gravel, 77 kg, 2.9 W/kg, bias −0.08, surge 0.06, slot 1 | 223 W, 35.5 km/h | 205 W, 10.2 km/h | cutting |

Five Tier-1 builds, kits from the catalog, and varied cosmetic frames give every
rider a distinct look. Signe keeps kom-dots on classic steel; Ingrid
wears fuchsia on an all-rounder. Freya keeps sunrise on an aero bike;
Hanna wears lime. Hugo rides a TT frame; Jonas wears plum on aero. Otto
keeps glacier; Leif wears cobalt on gravel. The tag is still the sure mark
inside 55 m.

With **Bot riders: All**, Linnea becomes Penguin (cast index 2), Hugo
Goblin (5), Peder Orc (7), Jonas Yeti (9), and Leif Cyber-Rider (11);
their watts, kits, and bikes stay as in the table unless a replacement
slot cycles another Tier-2 id.

## Passing

`patient` is today's rule. A closing speed above 0.3 m/s starts the
move inside a look-ahead of `(10 + closing * 1.4)` metres, clamped to
12–36. The rider eases back home once the wheel is clear, one slot at
a time, only into a free slot.

`early` uses the same shape from farther back. Closing above 0.15 m/s,
look-ahead 1.8 times as long, clamped to 20–64.

`cutting` uses the early look when the rider ahead is the player, and
the patient look for everyone else. The destination is the clear paved
slot nearest the player's slot. The player's own slot is not a place
to sit: `separate` already steps a bot off that slot inside 3.6 m, and
this does not fight it. One slot over is the cut. A cutter stays there
until they are at least 18 m ahead of the player, then eases home the
usual way.

## Placement

Rider `i` of `n` starts at `(i + 0.5) / n` of the lap, plus the seed
jitter. With even spacing, the default eight land near 300 m, 900 m, and so
on, with the last one a few hundred metres behind the line. Nobody
starts on the player's wheel. A course shorter than a kilometre still
spreads them. The old rule that shoved every pace rider 250 m off the
line was there to leave the start for the company. It goes away with
the company.

## What leaves `pp-bots`

The company path is the rotation this cast replaces. Remove it in the
same change, including the pieces that only exist to feed it.

- The name cursor and the list of 24 spare names.
- `pace_riders`, `smooth_s`, `retire_m`, and `spawn_m` on `BotConfig`. The session only sets `count`. A count above 12 is the full cast. A saved setting of 0–24 still loads. Zero is still an empty road.
- Player-power smoothing, the company scale, the gap nudge, and the soft-pedal floor.
- Retire and respawn. `Joined` and `Left` go with them. `Passed` and `PassedBy` stay.
- The long-ride promise that someone is inside 200 m for 80% of the time. That was the company pack.

Keep draft, the slot ease, the same-slot gap, cadence, and the standing flag.

## Tests

- Building the default peloton yields the first eight names, in order, with the flat watts in the table. Another seed keeps the names and moves the start positions.
- On a flat grade, power stays inside the surge band of `mass * flat_wkg`. On an 8% grade, Signe's power rises by about 30% and Linnea's falls by about 40%. Otto does not move.
- A stopped player does not stop the field. They ride their own watts.
- An early passer pulls out while the gap is still longer than a patient passer would allow. A cutter finishing a pass on the player is in a neighbouring slot, at least 18 m ahead, before easing home. Nobody shares a slot inside 3.6 m.
- Ids are stable across a ride. No rider appears or disappears.
- Frame rate still agrees, as in the current 30 Hz and 120 Hz check.

## Docs to update in that same change

- [bots.md](bots.md) becomes the cast, the draft, and the lanes. The company chapter goes.
- The bots paragraph in [session.md](session.md). The seed no longer chooses who is on the road.
- The bots row in [multiplayer.md](multiplayer.md). The host still simulates them. They ride their own watts, so they do not cluster on the host.
- The `pp-bots` line in [AGENTS.md](../AGENTS.md).

## Later

A pass toast that says the name. The events already carry it, and the
session throws them away. Fatigue, a sprint that ends, and a rider who
hunts the player's wheel for a whole climb are another pass after this
cast is on the road.
