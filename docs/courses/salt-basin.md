# Salt Basin

> **Status:** Implemented and polished (`courses/salt_basin/generate.rs`,
> `godot/routes/salt_basin/route.json`, `godot/themes/salt.json`,
> `godot/kits/playa_cairn.json`, `godot/kits/salt_works.json`,
> `pp_salt_crust`, `pp_playa_cairn`, `pp_salt_works`, `road_salt`,
> `Field::set_playa_basin`, `salt_playa` terrain shader mode in
> `godot/shaders/terrain.gdshader`, and `salt-flat` (`road_style == 4`)
> compacted salt-flats tire-track spans on the dry-lake stretches
> (`0–12 792 m` and `18 820–19 246 m`) while the Mesa Shelf climb, crest, and
> descent remain paved desert asphalt).
> Passes `./x course-check --strict` (geometry and road occupancy) with 0 errors
> and 0 warnings.
>
> Note on right-handed Y-up sides: starting at `(0, 0)` heading `+X` places the
> interior dry salt pan (`+Z`) on the rider's **right** (`open-right`,
> `cut_side: left`) and the outer desert mesa rim / Mesa Shelf cliff cuts on the
> rider's **left** (`side: left`).

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

Working title **Salt Basin**. Id `salt_basin`. Theme stem `salt`
([`godot/themes/salt.json`](../../godot/themes/salt.json)).
This is a wide salt-pan tempo loop: luminous flats, a dry lake, distant
mesas, one mesa-shelf kicker, then a sweeping return.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md),
[world.md](../world.md). Training use sits under
[training-first](../../.cursor/rules/training-first.mdc).

A later `courses/salt_basin/generate.rs` can copy the pack fields, start
pose, PLAN, elevation knots, zones, pins, and cliffs from this file.
The course geometry itself is fully specified. v1 rides the existing
`desert` theme and kits.

## Ride story

The rider leaves a flat pan-edge start and rolls onto a wide salt crust
with distant mesas already in the forward cone. The east shore holds a
long tempo line beside the dry lake, the windmill pump turning against
open sky. North-shore S-bends keep the pan in view while a wreck and an
abandoned well mark the empty flats. Past the west toe the road takes
one earned mesa-shelf kicker, holds a crest breather over the whole
basin, then sweeps back down the south shore to the finish arch. The
lap is a tempo circuit on luminous ground, with one climb that pays
for the height.

## Identity

| Field | Plan |
| --- | --- |
| Id | `salt_basin` |
| Name | Salt Basin |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `desert` |
| Mood | `cruising` |
| Bots | `false` |
| Arcade | `true` (default) |
| Training use | tempo / sweet-spot on the pan; endurance at easier watts |

**Mood `cruising`.** Tempo work wants a steady musical bed and mixed
pan bends. `solitary` belongs to Lonely Road and would relax the desert
straight cap and the ride-time dead-stretch gate. Cruising keeps the
`2 500 m` desert straight cap and the standard `120 s` / `180 s`
pacing gates in force.

**Bots `false`.** Tempo and sweet-spot are watt-target efforts. Draft
changes CdA and would spoil the force balance the rider is holding.
The open pan also reads quieter without a peloton. Tuning Loop keeps
bots off for measurement; Salt Basin keeps them off so the workout
stays honest.

A default indoor session is one lap at tempo, about `38 min` at
`200 W`, or two laps for a longer endurance day. The Mesa Shelf is
the single threshold block.

## Roster distinctness

Each shipped loop is a different road. Salt Basin changes planform,
elevation signature, and act order together.

| Shipped loop | What it is | How Salt Basin differs |
| --- | --- | --- |
| [Penguin Pass](../course.md#penguin-pass) | Alpine grand tour, high col, snow ridge, canyon descent | Desert playa kidney; `153.5 m` ascent; flats first, one late kicker |
| [Millbrook Crossing](../course.md#millbrook-crossing) | Alpine Figure-8 town and inland lake, grade-separated rock tunnel | Single kidney, dry pan, late shelf climb, no tunnel |
| [Redrock Caldera](../course.md#redrock-caldera) | Desert Figure-8 oasis, adobe town, sandstone arch, mesa lookout | Kidney around a dry lake; playa tempo then one shelf kicker; crest ruin |
| [Lonely Road](../course.md#lonely-road) | Solitary inland prairie highway, gentle swells | Desert pan; one `+7.09%` shelf wall after the flats; crest `136 m`; tempo identity |
| [Welcome to the Jungle](../course.md#welcome-to-the-jungle) | Tropical karst river-valley ring that starts on the crest | Starts on the pan floor; climb lands late; dry lake |
| [Tuning Loop](../course.md#tuning-loop) | True-flat farmland calibration circuit | Full tempo lap with swells and a real kicker |

Redrock Caldera already owns the desert Figure-8 oasis, adobe town,
sandstone arch, and mesa lookout. Salt Basin leaves those pins and
that skeleton unused. Lonely Road already owns the long solitary
highway with gentle swells.

Structural axes versus the roster:

1. **Planform:** asymmetric playa kidney around a dry lake.
2. **Elevation:** pan swells inside about `±0.5%`, then one late
   false-flat + wall kicker to `136.00 m`.
3. **Act order:** pan launch, east-shore tempo, north S-bends, late
   mesa-shelf kicker, sweeping return.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `19 240.000 m` |
| Total ascent | `153.5 m` (equals the descent) |
| Start elevation | `0.00 m` at the pan line |
| Crest elevation | `136.00 m` at `15 040.0 m` |
| Grade | `−4.87%` to `+7.09%` |
| Mesa-shelf net gain | `124.0 m` from the west toe (`12.00 m` at `12 791.9 m`) |
| Start / finish flat | `|grade| <= 0.5%` from `19 104 m` through `420 m` |
| Longest straight | `1 820.000 m` on the east pan |
| Minority turn share | `29.07%` (`610.0°` left / `250.0°` right) |
| Minimum plan clearance | `185.9 m` |
| Mesa compound bend | `200 → 108 → 200 m` arc-arc-arc |
| 200 W lap (default rider) | `37.67 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.
Trainer grade send follows the road.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Tidewater Headland proposes `16`. Salt Basin proposes `17`.
Copy these root fields onto `route.json`. Omit `water_table_y`.

| Field | Value |
| --- | --- |
| `name` | `Salt Basin` |
| `description` | `A 19.2 km desert playa tempo loop: luminous salt flats, a dry lake, distant mesas, one mesa-shelf kicker, and a sweeping return.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `desert` |
| `mood` | `cruising` |
| `bots` | `false` |
| `arcade` | `true` |
| `horizon_bearing_rad` | `0.285` |
| `catalog.builtin` | `true` |
| `catalog.order` | `17` |
| `records_key` | `route:salt_basin` |
| `badge_id` | `salt_basin` |
| `layout_seed` | `53` |

`horizon_bearing_rad` points from the start toward the east-shore mesa
line (`atan2(z, x)` of the SE shelf, from `+X` toward `+Z`).
`layout_seed` `53` is unused by shipped packs and by the Tidewater
(`7`), vineyard (`47`), and fjord (`41`) plans.

## Start pose

Coordinates: metres, right-handed, **Y up**. This plan calls **+X east** and
**+Z north**. Heading `0` points toward `+X`. A positive arc angle turns
toward `+Z`, which is right for the rider and left on this plan's mirrored
map ([coordinates.md](../coordinates.md)).

| Field | Value |
| --- | --- |
| `start.x` | `0.0` |
| `start.z` | `0.0` |
| `start.heading_rad` | `0.0` |

The rider launches east along the south pan shore. The dry lake sits
on the left (north) of the outbound shore.

## Planform

**Asymmetric playa kidney.** One closed ring wraps a dry salt pan.
The south shore holds the start/finish straight. The east shore is
the long tempo line. The north shore weaves left and right. The west
side bulges onto a mesa shelf for the kicker, then the south-west
sweep returns to the pan.

Travel order, counter-clockwise around the pan:

1. South launch heading east. Pan on the left.
2. South-shore S-kinks, then the SE corner onto the east shore.
3. East tempo straight, still pan-left, with inland kinks.
4. NE corner onto the north shore.
5. North S-bends, pan still in view.
6. Mesa approach and the compound `200 → 108 → 200 m` shelf bend.
7. West shelf, SW corner, south return, finish.

The lap is counter-clockwise, so left turns dominate. Right turns are
the pan S-kinks. Minority share is `29.07%`. No single-sign oval. No
parallel switchback comb. The only `R < 120 m` bend is the `108 m`
shelf arc. It is a true compound curve: `R 200 m` easement, `R 108 m`
tight arc, `R 200 m` easement, same sign, with no straight between
them (`1.8 × 108 = 194.4 m`, and `200 <= 400 m`).

```text
                         N
              ___________     north S-bends
           __/           \___
     mesa /                  \
    shelf |                   |
   kicker |    SALT  PAN      |  east tempo shore
          |    dry lake       |
           \                 /
            \____ start ____/  south shore
                         S
```

Start at the origin, east shore near `x = +3 650 m`, north shore near
`z = +5 410 m`, west shelf near `x = −2 770 m`.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 400.000 | — | — | 0.000 |
| 2 | arc | 320.0 | +14.0 | +0.244346 | 400.000 |
| 3 | line | 912.221 | — | — | 478.191 |
| 4 | arc | 340.0 | −16.0 | −0.279253 | 1 390.412 |
| 5 | line | 349.836 | — | — | 1 485.358 |
| 6 | arc | 300.0 | +18.0 | +0.314159 | 1 835.194 |
| 7 | line | 1 025.474 | — | — | 1 929.441 |
| 8 | arc | 310.0 | −14.0 | −0.244346 | 2 954.915 |
| 9 | line | 347.390 | — | — | 3 030.663 |
| 10 | arc | 380.0 | +110.0 | +1.919862 | 3 378.053 |
| 11 | line | 1 820.000 | — | — | 4 107.600 |
| 12 | arc | 330.0 | −20.0 | −0.349066 | 5 927.600 |
| 13 | line | 432.185 | — | — | 6 042.792 |
| 14 | arc | 300.0 | +24.0 | +0.418879 | 6 474.977 |
| 15 | line | 547.973 | — | — | 6 600.641 |
| 16 | arc | 320.0 | −18.0 | −0.314159 | 7 148.614 |
| 17 | line | 607.587 | — | — | 7 249.145 |
| 18 | arc | 290.0 | +16.0 | +0.279253 | 7 856.732 |
| 19 | line | 666.838 | — | — | 7 937.715 |
| 20 | arc | 400.0 | +112.0 | +1.954769 | 8 604.553 |
| 21 | line | 593.031 | — | — | 9 386.461 |
| 22 | arc | 260.0 | −28.0 | −0.488692 | 9 979.492 |
| 23 | line | 437.815 | — | — | 10 106.552 |
| 24 | arc | 240.0 | +34.0 | +0.593412 | 10 544.367 |
| 25 | line | 378.108 | — | — | 10 686.785 |
| 26 | arc | 250.0 | −26.0 | −0.453786 | 11 064.893 |
| 27 | line | 447.448 | — | — | 11 178.340 |
| 28 | arc | 230.0 | +32.0 | +0.558505 | 11 625.788 |
| 29 | line | 358.684 | — | — | 11 754.244 |
| 30 | arc | 270.0 | −20.0 | −0.349066 | 12 112.928 |
| 31 | line | 417.124 | — | — | 12 207.176 |
| 32 | arc | 300.0 | −32.0 | −0.558505 | 12 624.300 |
| 33 | line | 474.927 | — | — | 12 791.851 |
| 34 | arc | 200.0 | +16.0 | +0.279253 | 13 266.778 |
| 35 | arc | 108.0 | +38.0 | +0.663225 | 13 322.629 |
| 36 | arc | 200.0 | +16.0 | +0.279253 | 13 394.257 |
| 37 | line | 408.917 | — | — | 13 450.108 |
| 38 | arc | 280.0 | −22.0 | −0.383972 | 13 859.025 |
| 39 | line | 468.055 | — | — | 13 966.537 |
| 40 | arc | 260.0 | +18.0 | +0.314159 | 14 434.592 |
| 41 | line | 527.596 | — | — | 14 516.273 |
| 42 | arc | 250.0 | −20.0 | −0.349066 | 15 043.869 |
| 43 | line | 462.688 | — | — | 15 131.136 |
| 44 | arc | 270.0 | +16.0 | +0.279253 | 15 593.824 |
| 45 | line | 403.995 | — | — | 15 669.222 |
| 46 | arc | 360.0 | +108.0 | +1.884956 | 16 073.217 |
| 47 | line | 498.668 | — | — | 16 751.801 |
| 48 | arc | 300.0 | −18.0 | −0.314159 | 17 250.469 |
| 49 | line | 384.861 | — | — | 17 344.717 |
| 50 | arc | 310.0 | +20.0 | +0.349066 | 17 729.578 |
| 51 | line | 444.196 | — | — | 17 837.788 |
| 52 | arc | 290.0 | −16.0 | −0.279253 | 18 281.984 |
| 53 | line | 362.785 | — | — | 18 362.968 |
| 54 | arc | 300.0 | +18.0 | +0.314159 | 18 725.753 |
| 55 | line | 420.000 | — | — | 18 820.000 |

PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / south shore | `0` | `(0.00, 0.00)`, heading `0°` |
| SE corner | `3 378.1` | `(3 307.0, 545.9)`, heading `2°` |
| East tempo straight | `4 107.6–5 927.6` | heading `112°` |
| NE corner | `8 604.6` | `(2 247.7, 5 297.3)`, heading `114°` |
| Mesa toe | `12 791.9` | `(−1 006.9, 3 361.1)`, heading `186°` |
| Shelf compound | `13 266.8–13 450.1` | `200 → 108 → 200 m` |
| Crest straight | `14 516.3–15 043.9` | heading `252°` |
| SW corner | `16 073.2` | `(−2 740.9, 872.7)`, heading `248°` |
| Finish straight | `18 820.0` | `(−420.0, 0.00)`, heading `360°` |

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `0` along the PLAN above:

| Check | Result |
| --- | --- |
| End position | `(−0.000180, −0.000567)` |
| Close gap | `0.000595 m` |
| End heading | `0.000000°` |
| Horizontal length | `19 240.000 m` |
| Left / right | `610.0°` / `250.0°` |
| Minority share | `29.07%` |
| Longest straight | `1 820.000 m` |
| Straight CV | `0.541` |
| Minimum radius | `108.0 m` |
| Compound shelf bend | steps `34–36`: `arc 200 +16°`, `arc 108 +38°`, `arc 200 +16°` |
| Plan clearance (`> 200 m` along-track) | `185.9 m` at `13 258.8` / `13 462.1` |
| Footprint | `6 440.8 m` east-west by `5 534.6 m` north-south |
| Bounding box | `x −2 767.1 … 3 673.7`, `z 0.0 … 5 534.6` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor. The east straight stays under the
desert `2 500 m` cap. The `108 m` bend is arc-arc-arc.

## Path atlas

Stations sit about every `400–800 m`, plus every PLAN mark. Headings
are a turtle walk of the Horizontal PLAN from the start pose. Grade is
the `20 m` windowed sample. Enclosure and cut / open side follow the
zones. The forward cone is `±25°`. The pan stays on the left of this
counter-clockwise kidney, so the crust often opens beside the bars
while the cone holds a mesa, a hero, or the shelf.

| distance_m | heading_deg | grade_pct | enclosure | cut / open | Forward cone |
| --- | --- | --- | --- | --- | --- |
| `0.0` | `0.0` | `+0.00` | `open` | both open | mesas; watertower; pan opens left |
| `700.0` | `14.0` | `+0.39` | `open-left` | cut right, pan open left | mesas; pan left |
| `1 400.0` | `12.4` | `+0.45` | `open-left` | cut right, pan open left | mesas; pan left |
| `2 100.0` | `16.0` | `+0.45` | `open-left` | cut right, pan open left | mesas; pan left |
| `2 800.0` | `16.0` | `+0.42` | `open-left` | cut right, pan open left | mesas; pan left |
| `3 378.1` | `2.0` | `−0.41` | `open-left` | cut right, pan open left | mesas; SE corner; pan left |
| `4 107.6` | `112.0` | `+0.02` | `open-left` | cut right, pan open left | windmill; pan left |
| `4 700.0` | `112.0` | `+0.38` | `open-left` | cut right, pan open left | windmill; pan left |
| `5 300.0` | `112.0` | `+0.49` | `open-left` | cut right, pan open left | pan left; east tempo |
| `5 927.6` | `112.0` | `−0.40` | `open-left` | cut right, pan open left | pan left; east tempo end |
| `6 600.0` | `115.9` | `+0.48` | `open-left` | cut right, pan open left | pan left |
| `7 300.0` | `98.0` | `+0.37` | `open-left` | cut right, pan open left | pan left |
| `8 000.0` | `114.0` | `+0.26` | `open-left` | cut right, pan open left | pan left; NE corner ahead |
| `8 604.6` | `114.0` | `+0.23` | `open-left` | cut right, pan open left | pan left; NE corner |
| `9 200.0` | `199.3` | `+0.21` | `open-left` | cut right, pan open left | wreck; well beyond; pan left |
| `9 800.0` | `226.0` | `−0.41` | `open-left` | cut right, pan open left | well; temple; pan nearer the cone |
| `10 400.0` | `198.0` | `+0.33` | `open-left` | cut right, pan open left | well; temple; pan left |
| `11 000.0` | `232.0` | `+0.28` | `open-left` | cut right, pan open left | temple; pan left |
| `11 600.0` | `206.0` | `−0.30` | `open-left` | cut right, pan open left | pan left; mesa toe ahead |
| `12 200.0` | `219.5` | `−0.86` | `open-left` | cut right, pan open left | shelf approach; pan left |
| `12 791.9` | `186.0` | `+1.72` | `open-left` | cut right, pan open left | shelf; pan left |
| `13 266.8` | `186.0` | `+7.09` | `open-left` | cut right, pan open left | shelf wall; pan behind |
| `13 450.1` | `256.0` | `+6.92` | `open-left` | cut right, pan open left | ruin; shelf; pan left |
| `14 000.0` | `234.0` | `+5.64` | `open-left` | cut right, pan open left | ruin; shelf |
| `14 516.3` | `252.0` | `+4.63` | `open` | both open | ruin; crest lead; pan left |
| `15 043.9` | `252.0` | `+0.23` | `open-left` | cut right, pan open left | crest balcony; pan left |
| `15 550.0` | `232.0` | `−1.48` | `open` | both open | crest release; pan behind |
| `16 073.2` | `248.0` | `−3.09` | `open-left` | cut right, pan open left | SW corner; pan left |
| `16 650.0` | `339.8` | `−3.22` | `open-left` | cut right, pan open left | south return; pan left |
| `17 250.0` | `356.0` | `−4.73` | `open-left` | cut right, pan open left | mesas; watertower; finish; pan left |
| `17 850.0` | `358.0` | `−3.96` | `open-left` | cut right, pan open left | mesas; watertower; finish |
| `18 400.0` | `342.0` | `−3.85` | `open-left` | cut right, pan open left | watertower; finish |
| `18 820.0` | `360.0` | `−3.92` | `open` | both open | mesas; watertower; finish arch |
| `19 240.0` | `0.0` | `+0.00` | `open` | both open | mesas; watertower; pan opens left |

From the saddle the kidney reads as a left-hand pan. The crust opens
on the left of the south launch while distant mesas sit in the forward
cone, and the east tempo holds that same left-hand lake along the long
straight. North-shore S-bends swing the road toward the flats, so the
wreck, the well, and the far crust share the view. Past the west toe
the mesa wall takes the right shoulder and the compound shelf bend
compresses the corridor; the pan falls behind the bars. On the crest
straight the rider faces the shelf, and a look back over the left
parapet takes in the whole crust. The south-west sweep opens the pan
again on the left, then the finish straight puts mesas, the
watertower, and the arch back in the cone.

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W where the pan allows, and inside the
`120 s` desert-highway dead-stretch target.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Start / Sightline | `0–3 378.1 m` | Flat launch, pan opens, distant mesa weenie | Open south shore | `desert_watertower` |
| 2. East Shore Tempo | `3 378.1–8 604.6 m` | Long luminous flats, dry lake on the inside | Open east shore | `desert_windmill` |
| 3. North Shore Approach | `8 604.6–12 791.9 m` | Mixed S-bends, pan still visible | Open north shore | `wreck`; `abandoned_well` beat |
| 4. Mesa-Shelf Kicker | `12 791.9–15 669.2 m` | Inside cut, then crest release over the basin | Shelf cut, then open crest | `ruin` |
| 5. Sweeping Return | `15 669.2–19 240.0 m` | Open descent, south-shore sweep, finish arch | Open return | `cactus`; finish arch |

Act 1 puts the watertower in the start sightline. Act 4 holds a crest
breather of `|grade| <= 3%` from `14 960 m` to `15 760 m` before the
descent steepens past `−4%`.

## Elevation and grade

Closed-loop datum is the pan line. Crest `136.00 m` at `15 040.0 m`.
Climb from `12 791.9 m` (`12.00 m`) to `15 040.0 m` (`136.00 m`) gains
`124.0 m`. The `+7.09%` wall runs near `13 080–13 323 m`. The
`−4.87%` floor sits near `17 010 m`.

```text
3D m    grade
    0   .......... pan-edge start, watertower weenie
  420   .......... flat launch holds
 3378   #......... south shore into the SE corner
 4108   #......... east shore tempo, dry lake inside
 8605   #......... north shore S-bends, wreck & well
12792   ##........ mesa toe, false-flat into the wall
13323   ########## 7.1% shelf wall
14960   ###....... ease onto the crest
15040   #......... Mesa Shelf crest 136 m, ruin vista
15760   ###....... breather ends, sweep begins
17010   ########.. south-shore descent
19104   .......... finish straight
19240   .......... line
```

Knots below are the generator elevation table. Grade is the 20 m
windowed sample at that distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 200.0 | 0.00 | +0.00 |
| 420.0 | 0.00 | +0.20 |
| 700.0 | 1.10 | +0.39 |
| 980.0 | 2.20 | +0.40 |
| 1 340.0 | 3.70 | +0.43 |
| 1 720.0 | 5.40 | +0.45 |
| 2 100.0 | 7.10 | +0.45 |
| 2 480.0 | 8.80 | +0.43 |
| 2 860.0 | 10.40 | −0.02 |
| 3 120.0 | 9.20 | −0.44 |
| 3 378.1 | 8.10 | −0.41 |
| 3 740.0 | 6.70 | −0.37 |
| 4 107.6 | 5.40 | +0.02 |
| 4 520.0 | 7.00 | +0.38 |
| 4 940.0 | 8.60 | +0.43 |
| 5 330.0 | 10.50 | +0.49 |
| 5 720.0 | 12.40 | +0.04 |
| 6 120.0 | 10.80 | −0.43 |
| 6 475.0 | 9.20 | +0.01 |
| 6 850.0 | 11.00 | +0.48 |
| 7 249.1 | 12.90 | +0.42 |
| 7 550.0 | 14.00 | +0.32 |
| 7 937.7 | 15.10 | +0.27 |
| 8 270.0 | 15.95 | +0.25 |
| 8 604.6 | 16.80 | +0.23 |
| 9 000.0 | 17.60 | +0.20 |
| 9 386.5 | 18.40 | −0.07 |
| 9 780.0 | 17.05 | −0.38 |
| 10 106.6 | 15.70 | −0.04 |
| 10 544.4 | 17.15 | +0.30 |
| 11 064.9 | 18.60 | −0.07 |
| 11 350.0 | 17.40 | −0.36 |
| 11 754.2 | 16.20 | −0.27 |
| 12 112.9 | 15.30 | −0.60 |
| 12 207.2 | 14.40 | −0.62 |
| 12 624.3 | 13.20 | −0.50 |
| 12 791.9 | 12.00 | +1.72 |
| 13 080.0 | 24.00 | +5.63 |
| 13 322.6 | 41.20 | +7.00 |
| 13 450.1 | 50.00 | +6.92 |
| 13 859.0 | 78.40 | +6.82 |
| 13 966.5 | 85.60 | +6.17 |
| 14 434.6 | 112.00 | +5.51 |
| 14 516.3 | 116.40 | +4.63 |
| 14 640.0 | 121.20 | +4.32 |
| 14 720.0 | 125.00 | +4.50 |
| 14 800.0 | 128.40 | +3.87 |
| 14 880.0 | 131.20 | +3.75 |
| 14 940.0 | 133.60 | +3.50 |
| 15 000.0 | 135.40 | +2.25 |
| 15 040.0 | 136.00 | +0.59 |
| 15 131.1 | 135.70 | −0.53 |
| 15 280.0 | 134.60 | −0.93 |
| 15 440.0 | 132.80 | −1.30 |
| 15 669.2 | 129.40 | −2.04 |
| 15 870.0 | 124.20 | −2.72 |
| 16 073.2 | 118.40 | −3.09 |
| 16 410.0 | 107.20 | −3.27 |
| 16 751.8 | 96.20 | −3.95 |
| 17 000.0 | 84.60 | −4.77 |
| 17 250.5 | 72.40 | −4.72 |
| 17 500.0 | 61.00 | −4.66 |
| 17 729.6 | 50.10 | −4.35 |
| 18 000.0 | 39.40 | −3.89 |
| 18 282.0 | 28.60 | −3.84 |
| 18 500.0 | 20.20 | −3.65 |
| 18 725.8 | 12.40 | −3.74 |
| 18 820.0 | 8.60 | −3.92 |
| 18 920.0 | 4.80 | −3.53 |
| 19 000.0 | 2.20 | −2.91 |
| 19 070.0 | 0.40 | −1.95 |
| 19 100.0 | 0.00 | −0.67 |
| 19 240.0 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `153.5 m` | pass |
| Crest `136.00 m` | pass |
| Windowed grade `−4.87%` to `+7.09%` | pass (`+7.09%` near `13 092 m`; `−4.87%` near `17 010 m`) |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`19 104–420 m`) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`14 960–15 760 m`) |
| `14 940 m` stays outside the breather claim | pass (`+3.50%` at that knot) |
| No `R < 55 m` | pass (min `R 108 m`) |
| Descent never enters `R < 55 m` steeper than `−7%` | pass |
| `108 m` bend is compound arc-arc-arc | pass (steps `34–36`) |

Climb signature: **false flat + wall**. Acts 1–3 hold playa swells
inside about `±0.5%`. Act 4 steps onto the wall, then eases onto the
crest. Act 5 is a sweeping descent that eases before the finish
straight.

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below are planning estimates from the elevation knots, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Start / Sightline | `0–3 378.1 m` | `6.15 min` | `190–210 W` through the sprint, then settle to tempo |
| 2. East Shore Tempo | `3 378.1–8 604.6 m` | `9.41 min` | `200–230 W` tempo; sweet-spot `230–260 W` |
| 3. North Shore Approach | `8 604.6–12 791.9 m` | `7.23 min` | `200–230 W` tempo; sweet-spot `230–260 W` |
| 4. Mesa-Shelf Kicker | `12 791.9–15 669.2 m` | `10.69 min` | `210–240 W` seated; threshold `250–280 W` on the wall |
| 5. Sweeping Return | `15 669.2–19 240.0 m` | `4.19 min` | `180–210 W` recover, then tempo to the arch |
| **Lap** | **`19 240 m`** | **`37.67 min`** | **tempo with one climb** |

200 W speeds on this profile sit near `34.2 km/h` on the pan,
`11.3 km/h` on the `+7.1%` wall, and `58 km/h` on the `−4.9%` drop.

Endurance rides hold `160–180 W` on the pan and `170–190 W` on the
shelf. Two 200 W laps are about `75 min`.

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `playa_launch_sprint` | Playa Launch Sprint | sprint | `40–360 m` | — |
| `mesa_shelf` | Mesa Shelf | climb | `12 791.9–15 040.0 m` | Cat 3 |
| `basin_finish_sprint` | Basin Finish Sprint | sprint | `18 820–19 200 m` | — |

Mesa Shelf is Cat 3 from length and wall grade. El Mirador on Redrock
Caldera is also Cat 3; Salt Basin places this climb late, after the
pan tempo, and pairs it with a ruin crest.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Brief `parapet` on the crest overlook. `cut_side` is the mesa side on
the shelf; the pan stays on the open side. Crowds stay `none`.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pan_launch` | 0.0 | 420.0 | `open` | `none` | 0.45 | `none` | `none` |
| `south_shore` | 420.0 | 3 378.1 | `open-left` | `right` | 0.55 | `none` | `none` |
| `east_tempo` | 3 378.1 | 8 604.6 | `open-left` | `right` | 0.50 | `none` | `none` |
| `north_shore` | 8 604.6 | 12 791.9 | `open-left` | `right` | 0.55 | `none` | `none` |
| `mesa_toe` | 12 791.9 | 13 266.8 | `open-left` | `right` | 0.60 | `none` | `none` |
| `mesa_climb` | 13 266.8 | 14 516.3 | `open-left` | `right` | 0.50 | `none` | `none` |
| `crest_lead` | 14 516.3 | 14 960.0 | `open` | `none` | 0.40 | `none` | `none` |
| `crest_balcony` | 14 960.0 | 15 160.0 | `open-left` | `right` | 0.35 | `none` | `parapet` |
| `crest_release` | 15 160.0 | 15 669.2 | `open` | `none` | 0.40 | `none` | `none` |
| `shelf_descent` | 15 669.2 | 16 751.8 | `open-left` | `right` | 0.50 | `none` | `none` |
| `south_return` | 16 751.8 | 18 820.0 | `open-left` | `right` | 0.55 | `none` | `none` |
| `pan_finish` | 18 820.0 | 19 240.000 | `open` | `none` | 0.45 | `none` | `none` |

The crest `parapet` is the `200.0 m` `crest_balcony` span only, on the
pan-side overlook. Scatter density drops on the crust so the salt
floor stays luminous.

## Landmarks

Pins use existing desert kit ids. One hero per act sits in the
forward cone. Extra cactus pins keep pan beats inside the ride-time
target.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `desert_watertower` | 180.0 | `right` | 22.0 | 16.0 | false | Act 1 weenie on the start straight |
| `cactus` | 1 200.0 | `left` | 16.0 | 10.0 | false | South-shore pan beat |
| `cactus_b` | 2 400.0 | `right` | 18.0 | 10.0 | false | South-shore outer beat |
| `desert_windmill` | 5 000.0 | `left` | 22.0 | 14.0 | false | Act 2 east-shore hero, pan side |
| `cactus` | 5 500.0 | `right` | 16.0 | 10.0 | false | East tempo beat |
| `cactus_b` | 7 400.0 | `left` | 18.0 | 10.0 | false | East-shore pan beat |
| `wreck` | 9 800.0 | `right` | 14.0 | 8.0 | false | Act 3 north-shore hero |
| `abandoned_well` | 10 900.0 | `left` | 16.0 | 8.0 | false | Act 3 pan-side beat |
| `temple` | 11 800.0 | `vista` | 48.0 | 22.0 | false | Distant stone mass on the north pan |
| `cactus` | 12 500.0 | `right` | 16.0 | 10.0 | false | Mesa-toe beat |
| `cactus_b` | 13 600.0 | `left` | 18.0 | 10.0 | false | Climb pan-side beat |
| `ruin` | 15 080.0 | `right` | 28.0 | 18.0 | false | Act 4 crest hero, mesa side |
| `cactus` | 17 600.0 | `left` | 16.0 | 10.0 | false | Act 5 return beat |
| `cactus_b` | 18 400.0 | `right` | 18.0 | 10.0 | false | Finish-approach beat |

`ruin` at `15 080 m` sits within `120 m` of the `15 040 m` crest and
satisfies climb-crest payoff together with the breather.

Leave `adobe_row`, `adobe_square`, `mission_church`, `oasis_palms`,
`sandstone_arch`, and `lookout_tower` off this pack.

## Crossings

None. The dry lake needs no deck.

## Rivers

None. v1 omits `water_table_y`. A later brine sheet, if the pan needs
standing water, would be one flat table; any inlet or outlet would
still flow downhill and run world-length.

## Cliffs, galleries, surfaces, branch roads

**Galleries:** none.

**Surfaces:** none. The lap is smooth asphalt.

**Branch roads:** none.

**Cliffs:** the mesa shelf needs a designed cut on the climb. On the
westbound / southbound shelf, the mesa sits on the right.

| start_m | length_m | side | toe_m | crest_m | crest_height_m | slope_limit | fade_m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 13 080.0 | 1 360.0 | `right` | 7.2 | 10.5 | 18.0 | 20.0 | 36.0 |
| 15 669.2 | 404.0 | `right` | 7.2 | 10.0 | 14.0 | 20.0 | 36.0 |

The first face carries the climb. The second carries the upper
descent. Matching zones keep `cut_side: right`.

## Models and kits

v1 pins existing desert kit ids. Salt identity reads from the pan
planform, pale desert ground, distant mesas, and sparse roadside
kits.

| Kit id | Role | Reuse vs new |
| --- | --- | --- |
| `desert_watertower` | Act 1 weenie and finish sightline | reuse |
| `desert_windmill` | Act 2 east-shore hero | reuse |
| `wreck` | Act 3 north-shore hero | reuse |
| `abandoned_well` | Act 3 beat on the empty pan | reuse |
| `ruin` | Act 4 crest hero | reuse |
| `cactus` / `cactus_b` | Pan punctuation and Act 5 return beat | reuse |
| `temple` | Distant vista on the north pan | reuse |
| `lookout_tower` | unused on this pack | reuse elsewhere |
| `sandstone_arch` | unused on this pack | reuse elsewhere |
| `oasis_palms` | unused on this pack | reuse elsewhere |
| `adobe_row` / `adobe_square` | unused on this pack | reuse elsewhere |
| `mission_church` | unused on this pack | reuse elsewhere |

Scatter reuse: desert cactus, sandstone rocks, sage, dead trees, and
dead bushes from [`desert.json`](../../godot/themes/desert.json). Keep
props outside the `7.5 m` rural corridor.

Optional later meshes, only if shots show the pan cannot read as salt.
v1 does not depend on them.

| Proposed mesh id | Role |
| --- | --- |
| `pp_salt_crust` | pale polygonal crust patches on the dry lake floor |
| `pp_playa_cairn` | low survey cairn as a pan beat |
| `pp_salt_works` | weathered harvest shed, kept off the town kits |

## Engine, theme, and audio gaps

v1 rides `theme: "desert"`. A later `salt` theme is justified only
if the pan still reads as tan sand after layout, scatter, and shots.

| Gap | v1 | Later |
| --- | --- | --- |
| Ground colour | desert `sand` / `rock` layers | pale salt-crust ground layer or a `salt` theme if the lake floor stays too warm |
| Pan flatten | course zones and low local relief | Field bowl / playa flatten if terraced desert relief (`amplitude_m 180`, `terraced: true`) still rolls the lake |
| Scatter on crust | zone `scatter_density` | optional salt-only scatter table |
| Horizon | existing `mesa_volcano` | optional salt-flat haze; keep mesas |
| Audio | `desert` ambience, `desert-wind`, `desert-insects` | optional playa hush stem if the insect bed fights the empty pan |
| Water | dry pan | optional brine `water_table_y` with downhill inlets |
| Meshes | existing desert kits | `pp_salt_crust`, `pp_playa_cairn`, `pp_salt_works` if needed |

No new crossing style, gallery kind, or kit op is required for v1.

## Design-rule checklist

Planning targets against [course-design.md](../course-design.md). The
generator still has to prove them with `./x course-check --strict`.

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `37.67 min` lap; shelf `10.69 min`; beats inside the desert `120 s` target |
| Terrain-coherent routing | Pan shore, dry lake, mesa shelf contour |
| Compression → release | Open pan, shelf cut on the kicker, crest vista, open return |
| Weenies and earned height | Watertower in the start cone; shelf overlooks the pan |
| Distinct roster identity | Kidney + pan swells and late wall + pan-then-kicker acts |
| Mixed turns | `29.07%` minority share; left kidney plus right S-kinks |
| Straight diversity | Longest `1 820.000 m`; `CV 0.541` |
| No switchback comb | One eased `108 m` shelf bend, then contour |
| Corner easements | steps `34–36` are `200 → 108 → 200 m` with no intervening straight |
| Hairpin breathers | Min `R 108 m` sits outside the `< 75 m` hairpin gate |
| Safe descents | Floor `−4.87%`; min `R 108 m` |
| Varied climb signature | False flat + wall, then crest ease |
| Crossing deck | No crossing |
| Start / finish flat | `>= 150 m` of `|grade| <= 0.5%` straddling `0` |
| Crest payoff | `|grade| <= 3%` from `14 960 m` to `15 760 m`; `ruin` at `15 080 m` |
| Plan clearance | `185.9 m` |
| Open outsides | Pan kept open on the inside of the kidney |
| Furniture restraint | Default `none`; crest parapet on the balcony zone |
| Water downhill | Dry pan; no river |
| Scatter altitude | Desert bands cover ride elevations `0–136 m` |
| Review gate | Geometry is specified; generator and `./x course-check` still land later |

## Implementation order (later)

This file does not start that work. When a later session implements
the course, the order is:

1. Optional pan-flatten or salt-crust ground, only if desert relief
   still rolls the lake after the first bake.
2. Optional salt meshes, only if shots need
   them.
3. Generator under `courses/salt_basin/`, then
   `godot/routes/salt_basin/route.json`.
4. `./x course-check --strict`, review sheets, `./x course-shots`, and
   a [course.md](../course.md) row.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[course.md](../course.md), [art-direction.md](../art-direction.md), or
any other doc. It does not register `salt_basin` in the picker.
