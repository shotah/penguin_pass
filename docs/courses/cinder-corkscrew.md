# Cinder Corkscrew

> **Status:** Implemented (`courses/cinder_corkscrew/generate.rs`, `godot/routes/cinder_corkscrew/route.json`, `godot/themes/volcanic.json`).

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

**Cinder Corkscrew** (`cinder_corkscrew`) rides the `volcanic` theme
([`godot/themes/volcanic.json`](../../godot/themes/volcanic.json)),
whose `cinder_ash` terrain shader paints dark cinder ash, weathered
scoria, and cleaved basalt walls under the `mesa_volcano` horizon
(`pp_volcano_hero` flanked by a basalt volcanic plateau). This is a
rising volcanic workout: a cinder-field approach, a corkscrew climb
around a cone, a crater-rim traverse with a rock bore, and a fast
outer-flank descent. The track language is a spiral coil, then a rim,
then a flank drop. Redrock Caldera already owns the desert Figure-8
oasis. A switchback comb is the wrong mountain.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md),
[world.md](../world.md). Training use sits under
[training-first](../../.cursor/rules/training-first.mdc).

## Ride story

The rider leaves a flat cinder trailhead heading east, with the dark
cone already standing in the forward cone. The approach weaves across
the ash field, mixed left and right, until the south toe of the
volcano. The Cinder Corkscrew then winds left around the cone, radius
and pitch changing so the coils never stamp the same turn twice. From
the upper coil the rider looks down on the lower ribbon and sees the
height already earned. The crater-rim traverse holds the crest, looks
into the crater, and runs a short rock bore through a rim notch. The
road then leaves the rim, drops the outer west flank, and returns
across the cinder field to the finish arch. The lap is an indoor
threshold climb with a fast flank release.

## Identity

| Field | Plan |
| --- | --- |
| Id | `cinder_corkscrew` |
| Name | Cinder Corkscrew |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `volcanic` (new; `desert` is the rejected v1 stem) |
| Mood | `energetic` |
| Bots | `false` |
| Arcade | `true` (default) |
| Training use | threshold corkscrew climb, then a fast flank descent |

**Mood `energetic`.** The corkscrew is a hard seated block and the
flank drop runs near `60 km/h`. `cruising` belongs to tempo laps such
as Salt Basin. `solitary` belongs to Lonely Road.

**Bots `false`.** The corkscrew is a watt-target climb. Draft changes
CdA and would spoil the force balance the rider is holding. Tuning
Loop keeps bots off for measurement; this course keeps them off so
the climb stays honest.

A default indoor session is two or three laps. Two laps at the
suggested powers is about `35–40 min`. Three laps is a long climb
day. The Cinder Corkscrew is the threshold block.

## Why the theme stem is `volcanic`

Desert can supply the horizon. Shipping
[`desert.json`](../../godot/themes/desert.json) already sets
`horizon.kind` `mesa_volcano` and `has_volcano: true`, and
[art-direction.md](../art-direction.md) already names a dark volcano
cone on that stem. That horizon is the smallest honest reuse.

Desert ground cannot read as cinder. The same theme paints
`ground_style` `desert_sand`, tan sand and sandstone rock layers,
saguaro and desert-sage scatter, oasis palms at the dock, and a
`2 500 m` highway straight cap. Redrock Caldera already uses that
look for an oasis Figure-8. Salt Basin already uses it for a salt
pan. A cinder cone with saguaros and tan sand would be a biome
reskin.

| Desert field | Why it fails on Cinder Corkscrew |
| --- | --- |
| `ground_style` `desert_sand` | Tan sand, not grey-black scoria |
| Scatter `pp_saguaro_*` | Sonoran cactus on a cinder cone |
| Ground `sand` / `rock` sandstone | Mesa clay, not basalt and ash |
| Kits `cactus`, `oasis_palms`, `adobe_*` | Oasis and desert town language |
| `lint.max_straight_m` `2500` | Highway cap; a cone road hugs the flank |

`volcanic` is the planned stem. It keeps `horizon.kind`
`mesa_volcano` and `has_volcano: true`. Ground, scatter, and kits
change. An unknown stem today falls back to alpine meadow, a ridge
horizon, a `1 500 m` straight cap, and temperate crowds. The theme
file has to land before a strict visual pass. The PLAN, pins, and
wash waypoints do not wait on that slice.

## Roster distinctness

Each shipped loop is a different road. Cinder Corkscrew changes
planform, elevation signature, and act order together.

| Shipped loop | What it is | How Cinder Corkscrew differs |
| --- | --- | --- |
| [Penguin Pass](../course.md#penguin-pass) | Alpine grand tour, high col, snow ridge, canyon descent | Volcanic cone datum, corkscrew climb, crater rim, flank drop; no snow col, no alpine village |
| [Millbrook Crossing](../course.md#millbrook-crossing) | Alpine Figure-8 town and inland lake, grade-separated rock tunnel | Single cone circuit, no Figure-8, no lake, rim bore is a notch rather than an underpass |
| [Redrock Caldera](../course.md#redrock-caldera) | Desert Figure-8 oasis, adobe town, sandstone arch, mesa lookout | Corkscrew around a cone; no Figure-8, no oasis lagoon, no adobe town |
| [Lonely Road](../course.md#lonely-road) | Solitary inland prairie highway, gentle swells | Closed cone circuit, real climb, `132.2 m` ascent |
| [Welcome to the Jungle](../course.md#welcome-to-the-jungle) | Tropical karst ring that starts on the crest and descends first | Starts on the cinder field, climbs mid-lap, crater rim rather than a karst river |
| [Tuning Loop](../course.md#tuning-loop) | True-flat farmland calibration circuit | Climbing volcanic workout; Tuning Loop stays the speed-and-distance check |

Other planning rides:

| Planning ride | What it is | How Cinder Corkscrew differs |
| --- | --- | --- |
| [Salt Basin](salt-basin.md) | Desert playa tempo, one late mesa-shelf kicker, `desert` stem | Corkscrew climb around a cone; not a kidney around a dry lake |
| [Tidewater Headland](tidewater-headland.md) | Beach lollipop, lighthouse crest, `coast` stem | Inland cinder cone; no harbour, no tide, no headland |
| [Vineyard Terraces](vineyard-terraces.md) | Hillside wine stair, ridge, chapel descent, `vineyard` stem | Volcanic spiral and crater rim; no village stair, no mill race |
| [Fjord Shelf](fjord-shelf.md) | Cold cliff shelf, turf balcony, descent bore, `fjord` stem | Hot cinder cone; no fjord wall, no ferry quay |
| [Harbour Crit](harbour-crit.md) | Harbour-town criterium, cobbles, short kicker, `harbour` stem | Open cone circuit; no quay, no cobbles, no crit |

Structural axes versus the roster:

1. **Planform:** rising corkscrew cone. Approach, left-hand coil,
   crater-rim traverse, outer-flank descent, cinder-field return.
   Not a Figure-8, not a lollipop, not a kidney, not a criterium.
2. **Elevation:** one progressive corkscrew climb to a crater rim,
   then a fast flank drop. Not a snow col, not a late mesa kicker,
   not strand rollers, not a crit kicker.
3. **Act order:** cinder launch, cone approach, corkscrew climb,
   crater-rim crest, outer-flank descent, field return.

A pure single-sign spiral fails turn-balance. The corkscrew act
winds mostly left. Opposite-sign bends sit on the approach, the
rim, and the return so minority share stays at `26.28%`.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline. Do not store `grade` beside that centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `6 724.544 m` |
| Total ascent | `132.2 m` (equals the descent) |
| Start elevation | `0.00 m` at the cinder line |
| Crest elevation | `132.20 m` at `4 150.8 m` |
| Grade | `−7.00%` to `+8.59%` |
| Start / finish flat | `|grade| <= 0.5%` from `6 574 m` through `200 m` |
| Longest straight | `640.000 m` (`420.000 + 220.000`) |
| Wrapped start/finish straight | `510.980 m` (`400.000 + 110.980`) |
| Minority turn share | `26.28%` (`559.39°` left / `199.39°` right) |
| Minimum plan clearance | `112.5 m` |
| Minimum radius | `127.411 m` |
| Corkscrew radius | varies `179.7–924.6 m`; no four identical stacked turns |
| 200 W lap (default rider) | `13.93 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.
Trainer grade send follows the road.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Tidewater Headland proposes `16`. Salt Basin proposes `17`.
Vineyard Terraces proposes `18`. Fjord Shelf proposes `19`. Harbour
Crit proposes `20`. Proposed order `21` does not collide. Copy these
root fields onto `route.json`. Omit `water_table_y`.

| Field | Value |
| --- | --- |
| `name` | `Cinder Corkscrew` |
| `description` | `A 6.7 km volcanic loop: cinder-field approach, corkscrew climb around a cone, crater-rim traverse, and a fast outer-flank descent.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `volcanic` |
| `mood` | `energetic` |
| `bots` | `false` |
| `arcade` | `true` |
| `horizon_bearing_rad` | `0.224` |
| `catalog.builtin` | `true` |
| `catalog.order` | `21` |
| `records_key` | `route:cinder_corkscrew` |
| `badge_id` | `cinder_corkscrew` |
| `layout_seed` | `61` |

`horizon_bearing_rad` points from the start toward the cone centre
at `(2 280, 520)` (`atan2(z, x)` from `+X` toward `+Z`).
`layout_seed` `61` is unused by shipped packs and by the Tidewater
(`7`), Salt Basin (`53`), Vineyard (`47`), Fjord (`41`), and Harbour
(`20`) plans.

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

The rider launches east across the cinder field. The cone sits ahead
and to the left of the start heading.

## Planform

**Rising corkscrew cone.** A closed loop with a cinder-field stem,
a left-hand coil around the cone, a crater-rim traverse, an
outer-flank descent, and a field return. The cone centre sits near
`(2 280, 520)`. The south toe of the climb sits near `(2 280, 120)`.

Travel order, counter-clockwise on the climb:

1. Cinder launch heading east. Cone ahead.
2. Approach S-bends, mixed left and right, to the south toe.
3. Corkscrew climb, mostly left, cone on the left, radius and pitch
   changing.
4. Crater-rim traverse, still mostly left, with a right weave and a
   short rock bore.
5. Exit west off the rim onto the outer flank.
6. Outer-flank descent west, then south, then east into the finish.

The lap is left-dominant because the coil winds left. Right turns
are the approach kinks, the rim weave, the rim exit, and the return
corrections. Minority share is `26.28%`. No single-sign oval. No
parallel switchback comb. Minimum radius is `127.411 m`, so the
`R < 120 m` easement gate stays clear. The rim-exit arc is
`R 180 m` for `95.4°`.

```text
                         N
                    crater rim
                 _____________
               /               \
    corkscrew /     CONE        \  west exit
    (left coil)    crater        \
               \                 /
                \____ south ____/
    start ---- approach ------'
         cinder field
                         S
```

Start at the origin. Cone centre near `(2 280, 520)`. East coil
near `x = +2 630 m`. North coil near `z = +807 m`. West return
near `x = −241 m`.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 400.000 | — | — | 0.000 |
| 2 | arc | 320.000 | +14.0000 | +0.244346 | 400.000 |
| 3 | line | 228.400 | — | — | 478.191 |
| 4 | arc | 290.000 | −18.0000 | −0.314159 | 706.591 |
| 5 | line | 196.800 | — | — | 797.697 |
| 6 | arc | 275.000 | +16.0000 | +0.279253 | 994.497 |
| 7 | line | 214.200 | — | — | 1071.291 |
| 8 | arc | 305.000 | −12.0000 | −0.209440 | 1285.491 |
| 9 | line | 188.600 | — | — | 1349.370 |
| 10 | arc | 260.000 | +18.0000 | +0.314159 | 1537.970 |
| 11 | line | 172.400 | — | — | 1619.652 |
| 12 | arc | 285.000 | −16.0000 | −0.279253 | 1792.052 |
| 13 | line | 42.215 | — | — | 1871.639 |
| 14 | arc | 268.000 | −20.2279 | −0.353043 | 1913.854 |
| 15 | line | 152.771 | — | — | 2008.470 |
| 16 | arc | 312.000 | +18.2279 | +0.318137 | 2161.241 |
| 17 | line | 55.870 | — | — | 2260.499 |
| 18 | arc | 390.879 | +20.4573 | +0.357047 | 2316.369 |
| 19 | arc | 252.433 | +31.4709 | +0.549271 | 2455.932 |
| 20 | arc | 678.542 | +11.1308 | +0.194269 | 2594.586 |
| 21 | arc | 290.838 | +25.0011 | +0.436352 | 2726.405 |
| 22 | arc | 482.489 | +14.4902 | +0.252902 | 2853.313 |
| 23 | arc | 210.140 | +32.4437 | +0.566249 | 2975.335 |
| 24 | arc | 508.711 | +12.5483 | +0.219009 | 3094.327 |
| 25 | arc | 292.714 | +20.4054 | +0.356141 | 3205.739 |
| 26 | arc | 924.645 | +6.1984 | +0.108182 | 3309.987 |
| 27 | arc | 185.665 | +31.1586 | +0.543820 | 3410.017 |
| 28 | arc | 289.215 | +19.6398 | +0.342779 | 3510.986 |
| 29 | arc | 179.663 | +30.7390 | +0.536497 | 3610.122 |
| 30 | arc | 532.854 | −7.7664 | −0.135549 | 3706.511 |
| 31 | arc | 140.690 | +29.4817 | +0.514553 | 3778.739 |
| 32 | arc | 180.000 | −95.3988 | −1.665023 | 3851.131 |
| 33 | line | 420.000 | — | — | 4150.836 |
| 34 | line | 220.000 | — | — | 4570.836 |
| 35 | arc | 260.000 | −16.0000 | −0.279253 | 4790.836 |
| 36 | line | 240.000 | — | — | 4863.441 |
| 37 | arc | 230.000 | +18.0000 | +0.314159 | 5103.441 |
| 38 | line | 260.000 | — | — | 5175.698 |
| 39 | arc | 250.000 | −14.0000 | −0.244346 | 5435.698 |
| 40 | line | 280.000 | — | — | 5496.784 |
| 41 | arc | 220.000 | +16.0000 | +0.279253 | 5776.784 |
| 42 | line | 240.000 | — | — | 5838.220 |
| 43 | arc | 200.000 | +88.0000 | +1.535890 | 6078.220 |
| 44 | line | 36.924 | — | — | 6385.398 |
| 45 | arc | 127.411 | +86.0000 | +1.500983 | 6422.322 |
| 46 | line | 110.980 | — | — | 6613.564 |

PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / cinder field | `0` | `(0.00, 0.00)`, heading `0°` |
| South toe | `2 316.4` | `(2 280.00, 120.00)`, heading `0°` |
| East coil | `2 853.3` | `(2 629.24, 458.42)`, heading `88°` |
| North coil | `3 410.0` | `(2 280.00, 806.91)`, heading `174°` |
| Corkscrew end / rim lead | `3 706.5` | `(2 053.85, 650.57)`, heading `256°` |
| Rim traverse | `3 851.1` | `(2 022.16, 511.00)`, heading `277°` |
| Rim exit | `3 851.1–4 150.8` | `R 180 m` right `95.4°` |
| Outer west flank | `4 570.8` | `(1 430.19, 293.27)`, heading `182°` |
| West return | `6 078.2` | `(−62.05, 368.21)`, heading `186°` |
| Finish straight | `6 613.6` | `(−110.98, 0.00)`, heading `0°` |

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `0` along the PLAN above:

| Check | Result |
| --- | --- |
| End position | `(−0.001022, −0.003908)` |
| Close gap | `0.004039 m` |
| End heading | `0.000000°` |
| Horizontal length | `6 724.544 m` |
| Left / right | `559.39°` / `199.39°` |
| Minority share | `26.28%` |
| Longest straight | `640.000 m` |
| Straight CV | `0.677` |
| Minimum radius | `127.411 m` |
| Plan clearance (`> 200 m` along-track) | `112.5 m` at `1 877.4` / `4 154.8` |
| Footprint | `2 870.6 m` east-west by `807.9 m` north-south |
| Bounding box | `x −241.1 … 2 629.5`, `z 0.0 … 807.9` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor. The longest straight stays under the
rolling `1 500 m` cap planned for `volcanic`. No `R < 120 m` bend
needs an easement. Corkscrew radii and sweeps both vary.

## Path atlas

Stations along the lap. Distance is horizontal PLAN metres. Heading
is degrees from `+X` toward `+Z`. Grade is the planning window at
that station. Enclosure is the planned zone feel. Sight names what
the rider sees.

| Distance (m) | Heading | Grade | Enclosure | What the rider sees |
| --- | --- | --- | --- | --- |
| 0 | `0°` | `0.00%` | open field | Start arch; cone weenie ahead-left |
| 400 | `0°` | `+0.20%` | open field | Ash plain; cone growing in the forward cone |
| 1 100 | `12°` | `+0.55%` | open field | Cinder approach; first coil of the cone |
| 1 900 | `2°` | `+0.70%` | open field | South toe; lower flank of the cone |
| 2 316 | `0°` | `+2.92%` | open-left | Climb starts; cone on the left |
| 2 700 | `63°` | `+6.95%` | open-left | East coil; lower coil ribbon below |
| 3 100 | `135°` | `+7.70%` | open-left | North-east coil; crater rim ahead |
| 3 410 | `174°` | `+8.10%` | open-left | North coil; horizon mesas beyond the cone |
| 3 706 | `256°` | `+8.26%` | open-left | West coil; crater on the left |
| 3 851 | `277°` | `+6.77%` | canyon-cut | Rim notch; rock-tunnel mouth |
| 4 010 | `200°` | `+2.63%` | open | Crest breather; crater and horizon |
| 4 151 | `182°` | `+0.20%` | open | Rim exit; outer west flank opening |
| 4 571 | `182°` | `−5.98%` | open-right | Outer-flank descent; lower coil inland |
| 5 200 | `166°` | `−6.44%` | open-right | West ash slope; cone behind-right |
| 5 850 | `170°` | `−5.44%` | open | Field return; start arch far ahead |
| 6 385 | `274°` | `−4.10%` | open | South hook toward the finish |
| 6 614 | `0°` | `0.00%` | open | Finish straight; start/finish arch |
| 6 725 | `0°` | `0.00%` | open | Line |

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Cinder launch | `0–1 100 m` | Flat field, sprint, cone weenie | Open ash plain | `cinder_cone` vista |
| 2. Cone approach | `1 100–2 316 m` | Mixed S-bends to the south toe | Open field, then toe | `cinder_field` |
| 3. Cinder Corkscrew | `2 316–3 706 m` | Rising left coil, earned height | Open-left coil, cone inside | `cinder_cone`; lower coil below |
| 4. Crater rim | `3 706–4 310 m` | Rim traverse, bore, crest breather | Rim cut, then open crest | `crater_rim` |
| 5. Outer-flank descent | `4 310–6 078 m` | Fast west drop, wash deck | Open flank | `cinder_field` |
| 6. Field return | `6 078–6 725 m` | South hook and finish straight | Open field | finish arch |

Act 1 puts the cone in the start sightline. Act 4 holds a crest
breather of `|grade| <= 3%` from `4 010 m` to `4 310 m` before the
descent steepens past `−4%`.

## Elevation and grade

Closed-loop datum is the cinder line. Crest `132.20 m` at
`4 150.8 m`. Climb from `2 316.4 m` (`11.20 m`) to `4 150.8 m`
(`132.20 m`) gains `121.0 m`. The `+8.59%` pitch sits near
`3 620 m`. The `−7.00%` floor sits near `4 900 m`. Rim grade eases
through the bore.

```text
3D m    grade
    0   .......... cinder launch, cone weenie
  400   #......... false-flat ash field
 1100   #......... approach S-bends
 2316   ###....... south toe, corkscrew starts
 2700   ######.... east coil, +7%
 3300   #######... north coil, +7.9%
 3706   ########.. rim lead, +8.3%
 3851   ######.... rim traverse and bore
 4010   ##........ crest lead-in
 4151   .......... crater-rim crest 132 m
 4310   ###....... breather ends
 4571   ######.... outer-flank descent
 5200   ######.... west ash slope
 6078   #####..... field return
 6574   .......... finish flatten
 6725   .......... line
```

Knots below are the generator elevation table. Grade is the 20 m
windowed sample at that distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 200.0 | 0.00 | +0.00 |
| 400.0 | 0.00 | +0.20 |
| 800.0 | 1.60 | +0.47 |
| 1 200.0 | 3.80 | +0.58 |
| 1 600.0 | 6.20 | +0.60 |
| 2 000.0 | 8.60 | +0.71 |
| 2 316.4 | 11.20 | +2.92 |
| 2 500.0 | 20.40 | +5.81 |
| 2 700.0 | 33.60 | +6.95 |
| 2 900.0 | 48.20 | +7.45 |
| 3 100.0 | 63.40 | +7.70 |
| 3 300.0 | 79.00 | +7.85 |
| 3 500.0 | 94.80 | +7.92 |
| 3 706.5 | 111.20 | +8.26 |
| 3 778.7 | 117.40 | +8.02 |
| 3 851.1 | 122.80 | +6.77 |
| 3 930.0 | 127.60 | +4.79 |
| 4 010.0 | 130.40 | +2.63 |
| 4 090.0 | 131.80 | +1.20 |
| 4 150.8 | 132.20 | +0.20 |
| 4 230.0 | 132.00 | −0.88 |
| 4 310.0 | 130.80 | −2.25 |
| 4 390.0 | 128.40 | −4.21 |
| 4 570.8 | 118.60 | −5.98 |
| 4 790.8 | 104.20 | −6.57 |
| 5 000.0 | 90.40 | −6.60 |
| 5 200.0 | 77.20 | −6.44 |
| 5 435.7 | 62.40 | −6.13 |
| 5 650.0 | 49.60 | −5.84 |
| 5 850.0 | 38.20 | −5.44 |
| 6 078.2 | 26.40 | −5.34 |
| 6 180.0 | 20.80 | −5.85 |
| 6 280.0 | 14.60 | −6.47 |
| 6 360.0 | 9.20 | −6.88 |
| 6 420.0 | 5.00 | −6.30 |
| 6 470.0 | 2.20 | −4.55 |
| 6 510.0 | 0.80 | −2.75 |
| 6 540.0 | 0.20 | −1.29 |
| 6 574.0 | 0.00 | −0.29 |
| 6 724.5 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `132.2 m` | pass |
| Crest `132.20 m` | pass |
| Windowed grade `−7.00%` to `+8.59%` | pass |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`6 574–200 m`) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`4 010–4 310 m`) |
| No `R < 55 m` | pass (min `R 127.411 m`) |
| Descent never enters `R < 55 m` steeper than `−7%` | pass |
| Corkscrew stacking `|dy| >= 25 m` when legs pass within `120 m` | pass (min `dy 123.7 m`) |

Climb signature: **progressive ramp**. The toe starts near `+3%`,
the coil builds through `+7%` and `+8%`, then the rim eases onto
the crest. The descent is a fast flank drop that stays at or above
`−7.00%`.

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below are planning estimates from the elevation knots, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Cinder launch | `0–1 100 m` | `1.97 min` | `220–260 W` through the sprint, then settle to `200 W` |
| 2. Cone approach | `1 100–2 316 m` | `2.21 min` | `200–220 W` tempo |
| 3. Cinder Corkscrew | `2 316–3 706 m` | `5.28 min` | `240–270 W` seated threshold; do not spike the coil |
| 4. Crater rim | `3 706–4 310 m` | `1.74 min` | `180–210 W` recover, keep cadence |
| 5. Outer-flank descent | `4 310–6 078 m` | `1.89 min` | `160–200 W` on the drop |
| 6. Field return | `6 078–6 725 m` | `0.83 min` | `200–230 W` tempo to the arch |
| **Lap** | **`6 725 m`** | **`13.93 min`** | **threshold climb with a fast release** |

200 W speeds on this profile sit near `34 km/h` on the field,
`12 km/h` on the `+8%` coil, and `58 km/h` on the `−6.6%` flank.

Two laps at the suggested powers is a short indoor session. Three
laps is a one-hour climb day. The Cinder Corkscrew is the single
threshold block.

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `cinder_launch_sprint` | Cinder Launch Sprint | sprint | `80–380 m` | — |
| `cinder_corkscrew` | Cinder Corkscrew | climb | `2 316.4–4 150.8 m` | Cat 3 |
| `flank_dash` | Flank Dash | sprint | `5 200–5 650 m` | — |

The rim crest stays inside the climb segment so the effort has one
clock. The flank dash is the fast release, not a second climb.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Brief single-sided `parapet` on the crest overlook only. In Godot's
right-handed world (`right = (-tz, tx)`), the corkscrew coil turns
around the cone on rider-**right**, so `cut_side` is `right` (with
`enclosure: "open-left"` keeping the outer valley & lower ribbon
panorama open). On the westbound crest overlook and outer-flank
descent, the cone flank sits on rider-**left** (`cut_side: "left"`,
`enclosure: "open-right"` keeping the south cinder plain open).

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `cinder_launch` | 0.0 | 400.0 | `open` | `none` | 0.45 | `low` | `none` |
| `cinder_approach` | 400.0 | 2 316.4 | `open` | `none` | 0.70 | `low` | `none` |
| `corkscrew_coil` | 2 316.4 | 3 706.5 | `open-left` | `right` | 0.55 | `none` | `none` |
| `crater_rim` | 3 706.5 | 3 851.1 | `canyon-cut` | `both` | 0.35 | `none` | `none` |
| `rim_release` | 3 851.1 | 4 010.0 | `open` | `none` | 0.40 | `none` | `none` |
| `rim_crest` | 4 010.0 | 4 180.0 | `open` | `none` | 0.35 | `low` | `none` |
| `rim_overlook` | 4 180.0 | 4 310.0 | `open-right` | `left` | 0.35 | `low` | `parapet` |
| `flank_descent` | 4 310.0 | 6 078.2 | `open-right` | `left` | 0.60 | `none` | `none` |
| `field_return` | 6 078.2 | 6 574.0 | `open` | `none` | 0.65 | `low` | `none` |
| `cinder_finish` | 6 574.0 | 6 724.544 | `open` | `none` | 0.45 | `low` | `none` |

The crest `parapet` is the `130.0 m` `rim_overlook` span only.
Furniture does not follow the whole breather.

## Landmarks

Pins use volcanic kit ids under `godot/kits/` backed by CC0 Blender
models (`pp_cinder_block_*`, `pp_basalt_column_*`, `pp_crater_rim_rock`,
`pp_fumarole_vent`, `pp_cinder_scrub_a`, `pp_rim_cairn`). One hero per
act sits in the forward cone; coil overlook beacons use `rim_cairn` on
the open valley side while volcanic rock anchors sit on the cone flank.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `cinder_cone` | 160.0 | `right` | 44.0 | 28.0 | false | Act 1 launch weenie in forward sightline |
| `rim_cairn` | 360.0 | `right` | 12.0 | 8.0 | false | Trailhead survey cairn |
| `cinder_field` | 1 200.0 | `left` | 22.0 | 16.0 | false | Act 2 ash-field hero |
| `cinder_blocks` | 1 860.0 | `left` | 16.0 | 12.0 | false | Approach volcanic scoria outcrop |
| `cinder_cone` | 2 400.0 | `right` | 42.0 | 28.0 | false | South-toe cone flank anchor |
| `rim_cairn` | 2 650.0 | `left` | 12.0 | 8.0 | false | Lower-coil valley overlook beacon |
| `cinder_blocks` | 2 900.0 | `left` | 15.0 | 12.0 | false | Act 3 east-coil saddle-level scoria outcrop |
| `rim_cairn` | 3 230.0 | `left` | 12.0 | 8.0 | false | Upper-coil valley overlook beacon |
| `cinder_blocks` | 3 460.0 | `left` | 15.0 | 12.0 | false | North-coil saddle-level scoria outcrop |
| `crater_rim` | 3 920.0 | `right` | 18.0 | 18.0 | false | Act 4 post-tunnel rim release hero at saddle level |
| `crater_rim` | 4 155.0 | `left` | 20.0 | 22.0 | false | Crest hero, within `120 m` of the crest |
| `rim_cairn` | 4 205.0 | `right` | 12.0 | 8.0 | false | Crest overlook elevation survey beacon |
| `cinder_blocks` | 4 800.0 | `right` | 15.0 | 12.0 | false | Act 5 descent saddle-level scoria outcrop |
| `cinder_field` | 5 850.0 | `left` | 22.0 | 16.0 | false | Act 6 return hero (past descent cliff taper) |
| `sign` | 6 500.0 | `right` | 12.0 | 4.0 | false | Finish milestone |

`crater_rim` at `4 155 m` and `rim_cairn` at `4 205 m` sit right at
the `4 150.8 m` crest and satisfy climb-crest payoff together with the
breather.

Leave `wreck` (desert sandstone), `cactus`, `oasis_palms`, `adobe_row`,
`sandstone_arch`, and `lookout_tower` off this pack. Redrock Caldera
and Crater Bore already own those heroes.

## Crossings

Two single-span native `11.6 m` `stone-arch` decks (`pp_bridge`,
`DECK_H = 2.15 m`, `drop_m = 2.3 m`) carry the carriageway cleanly
over `cinder_wash` on the lower approach and the upper rim-exit
straight without floating piers.

| start_m (h) | length_m | drop_m | style | surface | Where |
| --- | --- | --- | --- | --- | --- |
| `1 690.2` | `11.6` | `2.3` | `stone-arch` | `smooth` | Lower approach over `cinder_wash` |
| `4 320.2` | `11.6` | `2.3` | `stone-arch` | `smooth` | Upper flank descent over `cinder_wash` |

No Figure-8 crossing.

## Rivers

One flank wash (`cinder_wash`). Water downhill only. No `water_table_y`.
The wash starts high on the north volcanic flank, passes directly under
the upper descent bridge `(1 673.5, 301.8)` at `127.7 m` (`2.3 m` below
the `130.0 m` deck), cascades down the flank under the lower approach
bridge `(1 677.0, 151.5)` at `4.5 m` (`2.3 m` below the `6.8 m` deck),
and runs south across the cinder plain until it leaves rider sight.

### `cinder_wash`

`width_m`: `6.0`. `depth_m`: `1.2`.

| x | z | water_y |
| --- | --- | --- |
| 1 746.0 | 430.0 | 136.00 |
| 1 708.0 | 366.0 | 131.50 |
| 1 672.3 | 314.0 | 128.50 |
| 1 672.3 | 301.8 | 128.15 |
| 1 672.5 | 286.0 | 127.40 |
| 1 674.5 | 235.0 | 68.00 |
| 1 677.0 | 151.5 | 4.50 |
| 1 680.0 | 70.0 | 2.20 |
| 1 684.0 | −20.0 | 1.20 |
| 1 688.0 | −140.0 | 0.60 |
| 1 692.0 | −280.0 | 0.20 |
| 1 696.0 | −440.0 | 0.00 |

`water_y` never increases. Resolved river heights stay below adjacent
ground and match the `2.3 m` bridge clearance at both crossings.

## Cliffs, galleries, surfaces, branch roads

**Gallery:** one crater-rim `rock-tunnel`, seated cleanly inside
Step 30 (`3 706.5..3 778.7 m`, gentle `R = 532.9 m` arc).

| Field | Value |
| --- | --- |
| `start_m` (h) | `3 712.0` |
| `length_m` | `64.0` |
| `kind` | `rock-tunnel` |
| `open_side` | `right` (ignored for `rock-tunnel`) |
| Grade | about `+8.2%` on the rim lead |

Reuse `pp_rock_tunnel_portal` and `pp_rock_tunnel_bay`. This is a
rim-notch bore, not a Millbrook underpass and not a snow avalanche
gallery. `pp_avalanche_gallery_bay` stays off this course.

**Surfaces:** none. The lap is smooth asphalt.

**Branch roads:** none.

**Cliffs:** varied basalt escarpments (`pp_crater_rim_rock`,
`pp_basalt_column_a/b`, `pp_cinder_block_a/b`, and `pp_rock_crag/slab_basalt`
creases on `volcanic` theme) with wide organic slope runs (`9–13 m`) and
natural scoria chutes between buttresses, kept clear of tunnel portals,
open crest, and the upper wash bridge (`+16 m` along-road taper margin).

| start_m (h) | length_m (h) | side | toe_m | crest_m | crest_height_m | slope_limit | fade_m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2 325.0 | 475.0 | `right` | 7.8 | 19.5 | 16.5 | 20.0 | 44.0 |
| 2 860.0 | 495.0 | `right` | 7.4 | 16.5 | 22.0 | 20.0 | 50.0 |
| 3 415.0 | 273.0 | `right` | 7.6 | 18.0 | 19.0 | 20.0 | 46.0 |
| 3 796.0 | 94.0 | `right` | 7.6 | 17.5 | 16.0 | 20.0 | 42.0 |
| 4 375.0 | 575.0 | `left` | 7.8 | 19.0 | 17.0 | 20.0 | 46.0 |
| 5 040.0 | 670.0 | `left` | 8.2 | 21.5 | 13.5 | 20.0 | 48.0 |

Three buttress escarpments carry the corkscrew cone flank on rider-right
with weathered chutes between them, stopping before the `3 712 m` tunnel
portal. A short rim wall frames the crater side right after the `3 776 m`
tunnel exit before the open crest. Two varied north-flank escarpments line
the outer-flank descent past the upper wash bridge and fade before the
`5 850 m` cinder field.

## Models and kits

Reuse only what still reads as volcanic cinder. Do not pin desert
`cactus` / saguaros, `oasis_palms`, adobe town kits, alpine `hut`,
or jungle stilt kits.

**Reuse candidates** (existing kits / meshes):

| Id | Use |
| --- | --- |
| `sign` | Trailhead, crest, and finish milestones (`pp_milestone`) |
| `wreck` | Approach beat, if the desert wreck still reads on ash |
| `bridge` | Wash deck (`pp_bridge`) |
| `pp_rock_tunnel_portal` / `pp_rock_tunnel_bay` | Rim bore |
| `pp_rock_crag_granite` / `pp_rock_slab_granite` | Temporary cinder scatter until basalt meshes land |
| start / finish arch | Existing gantry |

**Do not reuse:** `pp_saguaro_*`, `pp_palm_oasis_*`, `pp_adobe_*`,
`pp_sandstone_arch`, `pp_lookout_tower`, alpine pines as the
identity scatter, sandstone desert cliffs as the cone.

**NEW volcanic meshes** (one model, one later mesh-author pass each):

| Mesh id | Role |
| --- | --- |
| `pp_cinder_block_a` | Roadside scoria block |
| `pp_cinder_block_b` | Second scoria silhouette |
| `pp_basalt_column_a` | Rim colonnade fragment |
| `pp_basalt_column_b` | Second column fragment |
| `pp_cinder_scrub_a` | Sparse ash-field scrub |
| `pp_cone_massif` | Close cone / crater mass, if the horizon hero is not enough |
| `pp_fumarole_vent` | Rim steam vent |

**NEW kits:** `cinder_cone`, `cinder_field`, `cinder_blocks`,
`crater_rim`. Landmark pins in this file already use those ids.

Horizon hero on this course is the cone itself, staged in the start
forward cone. Distant mesas may stay on the `mesa_volcano` ring.

## New theme, ground, horizon, audio, climate

`volcanic` is the planned stem. Reuse `horizon.kind` `mesa_volcano`
and `has_volcano: true` from desert. Do not ship this loop on
`desert`.

| Theme field | Planning target |
| --- | --- |
| Stem | `volcanic` |
| `ground_style` | `cinder_ash` (new; not `desert_sand`) |
| `climate` | `hot`; `snow_becomes_dust: true` |
| `horizon.kind` | `mesa_volcano` (reuse) |
| `horizon.has_volcano` | `true` |
| `lint.max_straight_m` | `1500` (rolling / hills cap) |
| Scatter altitude | roadside bands must cover ride elevations `0–133 m` |

**Draft travel-poster volcanic palette.** Hex values are draft and
need a later [art-direction.md](../art-direction.md) lock. They are
not theme JSON yet.

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Sky zenith | `#6E8EAE` | Upper volcanic sky |
| Sky horizon | `#E2CDB4` | Pale ash horizon |
| Cinder haze | `#C4B09A` | Mid-distance dust |
| Fresh cinder | `#4A4548` | Dark ash field |
| Weathered scoria | `#6B5348` | Coil and rim rock |
| Basalt | `#3E444C` | Columns, bore, cone |
| Sulphur accent | `#C4B45A` | Sparse rim stain |
| Cone silhouette | `#5B6270` | Reuse the desert volcano cone |
| Cool shadow tint | `#2C3038` | Crater shade, lee flank |

Scatter targets: cinder blocks and sparse scrub on the field,
basalt columns on the rim, granite as a temporary stand-in only.
No saguaro, no wheat, no kapok.

Audio: reuse desert wind as a temporary bed. Planning ids:
`audio.ambience` `volcanic`, `wind_loop` `cinder-wind`,
`extra_loop` `fumarole-hiss`. Cowbell stays off.

Climate and crowds: hot volcanic. Desert dust wardrobes can stand
in until a later crowd slice. Alpine parkas do not belong on this
cone.

## Design-rule checklist

Planning targets against [course-design.md](../course-design.md).
The generator still has to prove them with `./x course-check --strict`.

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `13.93 min` lap; corkscrew `5.28 min`; beats `45–90 s` |
| Terrain-coherent routing | Cinder field, cone coil, crater rim, outer flank |
| Compression → release | Open field, coil, rim bore, crest, flank drop |
| Weenies and earned height | Cone in the start cone; coil overlooks the lower ribbon |
| Distinct roster identity | Corkscrew cone + rim + flank drop |
| Mixed turns | `26.28%` minority share; left coil plus right approach, rim, and return |
| Straight diversity | Longest `640.000 m`; `CV 0.677` |
| No switchback comb | Rising coil, not a hairpin ladder |
| Corner easements | Min `R 127.411 m`; no `R < 120 m` bend |
| Hairpin breathers | Min `R 127.411 m` sits outside the `< 75 m` hairpin gate |
| Safe descents | Floor `−7.00%`; min `R 127.411 m` |
| Varied climb signature | Progressive ramp, not one constant grade |
| Crossing deck | Wash deck on the `4 150.8–4 570.8 m` straight, grade about `−3.0%` |
| Start / finish flat | `>= 150 m` of `|grade| <= 0.5%` straddling `0` |
| Crest payoff | `|grade| <= 3%` from `4 010 m` to `4 310 m`; `crater_rim` at `4 160 m` |
| Plan clearance | `112.5 m` |
| Visual stacking | Coil pairs within `120 m` keep `>= 25 m` vertical; min `dy 123.7 m` |
| Open outsides | Outer flank kept open on the descent |
| Furniture restraint | Default `none`; rim parapet `130 m` |
| Water downhill | One wash that only falls |
| Scatter altitude | Bands must cover `0–133 m` ride elevation |
| Review gate | Geometry is specified; theme, kits, and meshes still land before a strict pass |

## Implementation notes

Implemented in `courses/cinder_corkscrew/generate.rs`, baked to
`godot/routes/cinder_corkscrew/route.json`, and riding
`godot/themes/volcanic.json`. Passes `./x course-check --strict` with
zero errors and zero warnings. Key polish fixes applied after initial
generation:

- Corrected Godot right-handed cone side (`cut_side: "right"`,
  `enclosure: "open-left"`) on the corkscrew coil and matched
  `rim_overlook` (`enclosure: "open-right"`, `cut_side: "left"`).
- Fixed curved `> 90°` cliff spans in `pp-ground` (`designed_face.rs`)
  so the `270°` corkscrew basalt cliff rises continuously along the
  inner cone flank instead of being culled by global endpoint planes,
  and cleared cliffs away from the tunnel portals and upper bridge.
- Aligned the `64 m` rock tunnel inside the gentle `R = 532.9 m` arc,
  seated both `11.6 m` stone-arch bridges (`drop_m = 2.3 m`) cleanly
  over `cinder_wash`, replaced desert `wreck` / Band-Aid `sign` pins
  with volcanic kits (`cinder_blocks`, `rim_cairn`, `crater_rim`), and
  switched the volcanic `mesa_volcano` horizon backdrop to basalt/scoria
  flanking `pp_volcano_hero`.
