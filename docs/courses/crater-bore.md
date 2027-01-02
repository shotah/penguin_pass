# Crater Bore

> **Status:** Implemented (`courses/crater_bore/generate.rs`, `godot/routes/crater_bore/route.json`, `godot/themes/volcanic.json`).

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

**Crater Bore** (`crater_bore`) rides the `volcanic` theme
([`godot/themes/volcanic.json`](../../godot/themes/volcanic.json)),
whose `cinder_ash` terrain shader paints dark cinder ash, weathered
scoria, and cleaved basalt walls under the `mesa_volcano` horizon. This
is a through-cone ride: the road climbs the outer ash slope, bores
through the cone, rides an inner crater bench beside a crater lake,
bores out the far wall, and descends the far flank.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md),
[world.md](../world.md). Training use sits under
[training-first](../../.cursor/rules/training-first.mdc). Other
planning rides: [Salt Basin](salt-basin.md),
[Tidewater Headland](tidewater-headland.md). A separate worker is
planning Cinder Corkscrew; this file does not copy that planform.

A later `courses/crater_bore/generate.rs` can copy the pack fields,
start pose, PLAN, elevation knots, zones, pins, galleries, rivers,
and cliffs from this file. The course geometry itself is fully
specified. v1 rides the existing `desert` theme and kits.

Later mesh work is Grok 5.

## Ride story

The rider leaves a flat ash-plain start heading north, with the cone
already standing in the forward cone. The road swings west across
the ash, then climbs the outer ash slope on the west flank. At the
top of that climb a stone portal opens and the **West Bore** carries
the rider through the cone on a mild grade. The inner portal releases
onto a crater bench. The lake sits below the road. The bench is not
an oval: west-bench and north-bench kinks keep mixing left and right
while the far rim stays in the sightline. The **East Bore** exits
through the far wall. The far flank then descends to the ash plain
and the finish arch. The lap is a seated climb with a mild-grade
interior, then a controlled descent. Power, grade, and the road stay
readable for the whole effort, including inside both bores.

## Identity

| Field | Plan |
| --- | --- |
| Id | `crater_bore` |
| Name | Crater Bore |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `volcanic` |
| Mood | `cruising` |
| Bots | `false` |
| Arcade | `false` |
| Training use | seated ash-slope climb, mild-grade interior, controlled descent |

**Mood `cruising`.** The ash climb is a seated tempo block. `energetic`
belongs to the Figure-8 town circuits. `solitary` belongs to Lonely
Road and would relax the desert straight cap and the ride-time gates.

**Bots `false`.** The climb and the interior tempo are watt-target
efforts. Draft changes CdA and would spoil the force balance the
rider is holding.

**Arcade `false`.** Fish and powerups change mass or CdA. A climb
through the cone wants the stored rider profile.

A default indoor session is two laps at the suggested powers, about
one hour at a steady `200 W`. The Ash Slope is the threshold block.
The trainer follows the mild bore grades; it does not spike in the
tunnel.

## Roster distinctness

Each shipped loop is a different road. Crater Bore changes planform,
elevation signature, and act order together.

| Loop | What it is | How Crater Bore differs |
| --- | --- | --- |
| [Penguin Pass](../course.md#penguin-pass) | Alpine grand tour, high col, snow ridge, canyon descent | Desert cone, two through-bores, crater interior, no snow col |
| [Millbrook Crossing](../course.md#millbrook-crossing) | Alpine Figure-8 town and inland lake, short rock-tunnel underpass | Single through-cone circuit, long bores, crater lake, no Figure-8 |
| [Redrock Caldera](../course.md#redrock-caldera) | Desert Figure-8 oasis, adobe town, sandstone arch, mesa lookout | Through-cone interior; no Figure-8, no oasis town, no El Mirador |
| [Lonely Road](../course.md#lonely-road) | Solitary inland prairie highway, gentle swells | Closed cone circuit, real climb, crater bench |
| [Welcome to the Jungle](../course.md#welcome-to-the-jungle) | Tropical karst ring that starts on the crest | Starts on the ash plain, climbs the outer slope, climax is the interior |
| [Tuning Loop](../course.md#tuning-loop) | True-flat farmland calibration circuit | Climbing cone workout with `139.7 m` of ascent |
| [Salt Basin](salt-basin.md) (planning) | Desert playa kidney, dry lake, one late mesa kicker | Road goes through the cone; crater lake sits in a bowl, not a playa |
| Cinder Corkscrew (planning, other worker) | Coils the **outside** of a cone | This ride's climax is the **interior**. The PLAN does not coil the outer cone |

Structural axes versus the roster:

1. **Planform:** through-cone circuit. Outer ash approach, west bore,
   partial inner bench, east bore, far-flank descent. Not a corkscrew
   coil, not a Figure-8, not a playa kidney.
2. **Elevation:** outer-slope staircase to the west portal, mild bore
   grades, gentle inner bench, far-flank descent. Not a playa tempo
   with one late kicker, not a snow col.
3. **Act order:** ash launch, west ash, outer climb, west bore, crater
   bench, east bore, far-flank descent, ash return.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline. Do not store `grade` beside that centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `14 547.121 m` |
| 3D length estimate | `14 553.4 m` (bake later) |
| Total ascent | `139.7 m` (equals the descent) |
| Start elevation | `0.00 m` at the ash line |
| Crest elevation | `139.68 m` at `7 528.3 m` |
| Grade | `−5.80%` to `+8.40%` |
| Crater `water_table_y` | `−4.80 m` (ash road sits `4.80 m` above the lake plane) |
| Start / finish flat | `|grade| <= 0.5%` from `14 320 m` through `200 m` |
| Longest straight | `842.000 m` merged south run (`122.000 + 720.000`) |
| Wrapped start/finish | `827.435 m` (`380.000 + 447.435`) |
| Minority turn share | `39.41%` (`670.0°` left / `1 030.0°` right) |
| Inner-bench minority share | `50.00%` (`180.0°` left / `180.0°` right) |
| Minimum plan clearance | `174.2 m` |
| Minimum radius | `90.0 m`, compound easements `162 → 90 → 162 m` |
| Galleries | `2` (`rock-tunnel`) |
| 200 W lap (default rider) | `29.20 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.
Trainer grade send follows the road.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Planning rides already propose `16`–`20`. Copy these root
fields onto `route.json`. `catalog.order` `23` is reserved for this
pack.

| Field | Value |
| --- | --- |
| `name` | `Crater Bore` |
| `description` | `A 14.5 km through-cone ride: outer ash slope, west bore into the crater, inner bench beside the lake, east bore, and a far-flank descent.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `volcanic` |
| `mood` | `cruising` |
| `bots` | `false` |
| `arcade` | `false` |
| `horizon_bearing_rad` | `1.687` |
| `water_table_y` | `-4.80` |
| `catalog.builtin` | `true` |
| `catalog.order` | `23` |
| `records_key` | `route:crater_bore` |
| `badge_id` | `crater_bore` |
| `layout_seed` | `61` |

`horizon_bearing_rad` points from the start toward the crater lake
centre near `(−450, 3 850)` (`atan2(z, x)` from `+X` toward `+Z`).
`layout_seed` `61` is unused by shipped packs and by the Tidewater
(`7`), harbour (`20`), fjord (`41`), vineyard (`47`), and salt (`53`)
plans.

## Start pose

Coordinates: metres, right-handed, **Y up**. This plan calls **+X east** and
**+Z north**. Heading `0` points toward `+X`. A positive arc angle turns
toward `+Z`, which is right for the rider and left on this plan's mirrored
map ([coordinates.md](../coordinates.md)).

| Field | Value |
| --- | --- |
| `start.x` | `0.0` |
| `start.z` | `0.0` |
| `start.heading_rad` | `1.5707963267948966` |

The rider launches north along the ash plain. The cone stands ahead.

## Planform

**Through-cone circuit.** A closed loop that pierces the cone. The
road does not coil the outer flank. The west bore enters the cone.
The inner bench circles part of the crater lake with mixed kinks.
The east bore leaves the cone. The far flank carries the descent.

Travel order:

1. Ash launch heading north. Cone ahead.
2. West ash traverse, still mixed kinks.
3. Outer ash climb north on the west flank.
4. West Bore heading east through the cone.
5. Inner crater bench: west bench northbound, then north bench
   eastbound, lake on the inside, mixed kinks.
6. East Bore heading east out of the far wall.
7. Far-flank descent south.
8. South ash return west, then north into the finish.

Right turns dominate because the loop uses right-hand quadrant
turns onto the west flank, into the bores, and down the far flank.
Left and right kinks on every leg keep the minority share at
`39.41%`. The inner bench itself is `50.00%` mixed; it is not a
single-sign oval. No parallel switchback comb. Every `R < 120 m`
bend is a compound curve: `180 → 100 → 180 m`, `168 → 92 → 168 m`,
or `162 → 90 → 162 m`.

```text
                         N   inner north bench
                    west bore ---- crater lake ---- east bore
                   /        \                    /         \
           west ash climb    \                  /     far-flank
                   |          inner west bench /       descent
                   |                                    |
           west ash traverse                       east ash
                   |                                    |
           ash launch  *================================+
           start / finish
                         S
```

Start at the origin. West flank near `x = −1 860 m`. Inner bench
near `z = 3 400–4 280 m`. Far flank near `x = +1 190 m`. South
return near `z = −570 m`.

Cone planning centre: `(−450, 3 850)`. Lake radius about `280 m`.
Inner bench sits outside the lake and inside the rim. Outer ash
roads stay outside the cone.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 380.000 | — | — | 0.000 |
| 2 | arc | 280.0 | −16.0 | −0.279253 | 380.000 |
| 3 | line | 154.000 | — | — | 458.191 |
| 4 | arc | 280.0 | +16.0 | +0.279253 | 612.191 |
| 5 | line | 142.000 | — | — | 690.382 |
| 6 | arc | 260.0 | +22.0 | +0.383972 | 832.382 |
| 7 | line | 130.000 | — | — | 932.214 |
| 8 | arc | 260.0 | −22.0 | −0.383972 | 1062.214 |
| 9 | line | 124.000 | — | — | 1162.047 |
| 10 | arc | 240.0 | −28.0 | −0.488692 | 1286.047 |
| 11 | line | 118.000 | — | — | 1403.333 |
| 12 | arc | 240.0 | +28.0 | +0.488692 | 1521.333 |
| 13 | line | 112.000 | — | — | 1638.619 |
| 14 | arc | 180.0 | +20.0 | +0.349066 | 1750.619 |
| 15 | arc | 100.0 | +50.0 | +0.872665 | 1813.451 |
| 16 | arc | 180.0 | +20.0 | +0.349066 | 1900.718 |
| 17 | line | 168.000 | — | — | 1963.550 |
| 18 | arc | 230.0 | −16.0 | −0.279253 | 2131.550 |
| 19 | line | 132.000 | — | — | 2195.778 |
| 20 | arc | 230.0 | +16.0 | +0.279253 | 2327.778 |
| 21 | line | 148.000 | — | — | 2392.006 |
| 22 | arc | 210.0 | −18.0 | −0.314159 | 2540.006 |
| 23 | line | 120.000 | — | — | 2605.979 |
| 24 | arc | 210.0 | +18.0 | +0.314159 | 2725.979 |
| 25 | line | 156.000 | — | — | 2791.953 |
| 26 | arc | 200.0 | −14.0 | −0.244346 | 2947.953 |
| 27 | line | 126.000 | — | — | 2996.822 |
| 28 | arc | 200.0 | +14.0 | +0.244346 | 3122.822 |
| 29 | line | 140.000 | — | — | 3171.691 |
| 30 | arc | 220.0 | −16.0 | −0.279253 | 3311.691 |
| 31 | line | 118.000 | — | — | 3373.127 |
| 32 | arc | 220.0 | +16.0 | +0.279253 | 3491.127 |
| 33 | line | 134.000 | — | — | 3552.562 |
| 34 | arc | 168.0 | −20.0 | −0.349066 | 3686.562 |
| 35 | arc | 92.0 | −50.0 | −0.872665 | 3745.205 |
| 36 | arc | 168.0 | −20.0 | −0.349066 | 3825.491 |
| 37 | line | 126.000 | — | — | 3884.134 |
| 38 | arc | 200.0 | −18.0 | −0.314159 | 4010.134 |
| 39 | line | 108.000 | — | — | 4072.965 |
| 40 | arc | 200.0 | +18.0 | +0.314159 | 4180.965 |
| 41 | line | 114.000 | — | — | 4243.797 |
| 42 | arc | 190.0 | −16.0 | −0.279253 | 4357.797 |
| 43 | line | 102.000 | — | — | 4410.855 |
| 44 | arc | 190.0 | +16.0 | +0.279253 | 4512.855 |
| 45 | line | 98.000 | — | — | 4565.913 |
| 46 | arc | 210.0 | −20.0 | −0.349066 | 4663.913 |
| 47 | line | 110.000 | — | — | 4737.217 |
| 48 | arc | 210.0 | +20.0 | +0.349066 | 4847.217 |
| 49 | line | 104.000 | — | — | 4920.521 |
| 50 | arc | 168.0 | −20.0 | −0.349066 | 5024.521 |
| 51 | arc | 92.0 | −50.0 | −0.872665 | 5083.164 |
| 52 | arc | 168.0 | −20.0 | −0.349066 | 5163.449 |
| 53 | line | 176.000 | — | — | 5222.092 |
| 54 | line | 256.000 | — | — | 5398.092 |
| 55 | line | 72.000 | — | — | 5654.092 |
| 56 | arc | 162.0 | +20.0 | +0.349066 | 5726.092 |
| 57 | arc | 90.0 | +50.0 | +0.872665 | 5782.641 |
| 58 | arc | 162.0 | +20.0 | +0.349066 | 5861.181 |
| 59 | line | 64.000 | — | — | 5917.729 |
| 60 | arc | 190.0 | −16.0 | −0.279253 | 5981.729 |
| 61 | line | 56.000 | — | — | 6034.787 |
| 62 | arc | 190.0 | +16.0 | +0.279253 | 6090.787 |
| 63 | line | 60.000 | — | — | 6143.845 |
| 64 | arc | 180.0 | −18.0 | −0.314159 | 6203.845 |
| 65 | line | 52.000 | — | — | 6260.394 |
| 66 | arc | 180.0 | +18.0 | +0.314159 | 6312.394 |
| 67 | line | 58.000 | — | — | 6368.943 |
| 68 | line | 48.000 | — | — | 6426.943 |
| 69 | arc | 162.0 | −20.0 | −0.349066 | 6474.943 |
| 70 | arc | 90.0 | −50.0 | −0.872665 | 6531.491 |
| 71 | arc | 162.0 | −20.0 | −0.349066 | 6610.031 |
| 72 | line | 70.000 | — | — | 6666.580 |
| 73 | arc | 190.0 | +14.0 | +0.244346 | 6736.580 |
| 74 | line | 54.000 | — | — | 6783.006 |
| 75 | arc | 190.0 | −14.0 | −0.244346 | 6837.006 |
| 76 | line | 60.000 | — | — | 6883.431 |
| 77 | arc | 180.0 | +16.0 | +0.279253 | 6943.431 |
| 78 | line | 52.000 | — | — | 6993.697 |
| 79 | arc | 180.0 | −16.0 | −0.279253 | 7045.697 |
| 80 | line | 58.000 | — | — | 7095.962 |
| 81 | arc | 175.0 | +12.0 | +0.209440 | 7153.962 |
| 82 | line | 50.000 | — | — | 7190.614 |
| 83 | arc | 175.0 | −12.0 | −0.209440 | 7240.614 |
| 84 | line | 56.000 | — | — | 7277.266 |
| 85 | arc | 170.0 | +14.0 | +0.244346 | 7333.266 |
| 86 | line | 48.000 | — | — | 7374.805 |
| 87 | arc | 170.0 | −14.0 | −0.244346 | 7422.805 |
| 88 | line | 64.000 | — | — | 7464.344 |
| 89 | line | 128.000 | — | — | 7528.344 |
| 90 | line | 192.000 | — | — | 7656.344 |
| 91 | line | 88.000 | — | — | 7848.344 |
| 92 | arc | 168.0 | −20.0 | −0.349066 | 7936.344 |
| 93 | arc | 92.0 | −50.0 | −0.872665 | 7994.987 |
| 94 | arc | 168.0 | −20.0 | −0.349066 | 8075.272 |
| 95 | line | 150.000 | — | — | 8133.915 |
| 96 | arc | 210.0 | +18.0 | +0.314159 | 8283.915 |
| 97 | line | 128.000 | — | — | 8349.889 |
| 98 | arc | 210.0 | −18.0 | −0.314159 | 8477.889 |
| 99 | line | 120.000 | — | — | 8543.862 |
| 100 | arc | 200.0 | +22.0 | +0.383972 | 8663.862 |
| 101 | line | 112.000 | — | — | 8740.657 |
| 102 | arc | 200.0 | −22.0 | −0.383972 | 8852.657 |
| 103 | line | 136.000 | — | — | 8929.451 |
| 104 | arc | 190.0 | +16.0 | +0.279253 | 9065.451 |
| 105 | line | 122.000 | — | — | 9118.509 |
| 106 | arc | 190.0 | −16.0 | −0.279253 | 9240.509 |
| 107 | line | 130.000 | — | — | 9293.567 |
| 108 | arc | 200.0 | +20.0 | +0.349066 | 9423.567 |
| 109 | line | 116.000 | — | — | 9493.380 |
| 110 | arc | 200.0 | −20.0 | −0.349066 | 9609.380 |
| 111 | line | 148.000 | — | — | 9679.193 |
| 112 | arc | 210.0 | +18.0 | +0.314159 | 9827.193 |
| 113 | line | 138.000 | — | — | 9893.167 |
| 114 | arc | 210.0 | −18.0 | −0.314159 | 10031.167 |
| 115 | line | 130.000 | — | — | 10097.140 |
| 116 | arc | 190.0 | +20.0 | +0.349066 | 10227.140 |
| 117 | line | 116.000 | — | — | 10293.463 |
| 118 | arc | 190.0 | −20.0 | −0.349066 | 10409.463 |
| 119 | line | 124.000 | — | — | 10475.785 |
| 120 | arc | 200.0 | +16.0 | +0.279253 | 10599.785 |
| 121 | line | 110.000 | — | — | 10655.636 |
| 122 | arc | 200.0 | −16.0 | −0.279253 | 10765.636 |
| 123 | line | 134.000 | — | — | 10821.486 |
| 124 | arc | 180.0 | +22.0 | +0.383972 | 10955.486 |
| 125 | line | 104.000 | — | — | 11024.601 |
| 126 | arc | 180.0 | −22.0 | −0.383972 | 11128.601 |
| 127 | line | 120.000 | — | — | 11197.716 |
| 128 | arc | 210.0 | +18.0 | +0.314159 | 11317.716 |
| 129 | line | 126.000 | — | — | 11383.690 |
| 130 | arc | 210.0 | −18.0 | −0.314159 | 11509.690 |
| 131 | line | 118.000 | — | — | 11575.663 |
| 132 | arc | 190.0 | +16.0 | +0.279253 | 11693.663 |
| 133 | line | 108.000 | — | — | 11746.721 |
| 134 | arc | 190.0 | −16.0 | −0.279253 | 11854.721 |
| 135 | line | 122.000 | — | — | 11907.779 |
| 136 | line | 720.000 | — | — | 12029.779 |
| 137 | arc | 168.0 | −20.0 | −0.349066 | 12749.779 |
| 138 | arc | 92.0 | −50.0 | −0.872665 | 12808.422 |
| 139 | arc | 168.0 | −20.0 | −0.349066 | 12888.708 |
| 140 | line | 132.000 | — | — | 12947.351 |
| 141 | arc | 230.0 | +14.0 | +0.244346 | 13079.351 |
| 142 | line | 98.000 | — | — | 13135.550 |
| 143 | arc | 230.0 | −14.0 | −0.244346 | 13233.550 |
| 144 | line | 144.000 | — | — | 13289.750 |
| 145 | arc | 210.0 | +16.0 | +0.279253 | 13433.750 |
| 146 | line | 90.000 | — | — | 13492.393 |
| 147 | arc | 210.0 | −16.0 | −0.279253 | 13582.393 |
| 148 | line | 261.079 | — | — | 13641.036 |
| 149 | arc | 168.0 | −20.0 | −0.349066 | 13902.115 |
| 150 | arc | 92.0 | −50.0 | −0.872665 | 13960.758 |
| 151 | arc | 168.0 | −20.0 | −0.349066 | 14041.043 |
| 152 | line | 447.435 | — | — | 14099.686 |

PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / ash line | `0` | `(0.00, 0.00)`, heading `90°` |
| West turn | `1 963.6` | `(−43.03, 1 837.44)`, heading `180°` |
| West-flank toe | `3 884.1` | `(−1 862.93, 2 163.79)`, heading `90°` |
| West portal | `5 398.1` | `(−1 405.62, 3 404.50)`, heading `0°` |
| West Bore emerge | `5 654.1` | `(−1 149.62, 3 404.50)`, heading `0°` |
| Inner west bench | `6 474.9` | `(−894.80, 4 072.74)`, heading `90°` |
| Inner north bench | `6 666.6` | `(−775.84, 4 191.71)`, heading `0°` |
| Crest | `7 528.3` | `(76.21, 4 284.09)`, heading `0°` |
| East portal | `7 656.3` | `(204.21, 4 284.09)`, heading `0°` |
| East Bore exit | `7 848.3` | `(396.21, 4 284.09)`, heading `0°` |
| Far-flank south | `8 133.9` | `(606.79, 4 161.52)`, heading `270°` |
| South return | `12 947.4` | `(1 068.31, −491.56)`, heading `180°` |
| Finish straight | `14 099.7` | `(0.00, −447.44)`, heading `90°` |

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `1.5707963267948966` along the PLAN
above:

| Check | Result |
| --- | --- |
| End position | `(0.000440, 0.004196)` |
| Close gap | `0.004219 m` |
| End heading | `90.000000°` |
| Horizontal length | `14 547.121 m` |
| Left / right | `670.0°` / `1 030.0°` |
| Minority share | `39.41%` |
| Inner-bench minority share | `50.00%` |
| Longest straight | `842.000 m` merged south run |
| Wrapped start/finish | `827.435 m` |
| Straight CV | `0.977` |
| Minimum radius | `90.0 m` |
| Plan clearance (`> 200 m` along-track) | `174.2 m` at `5 722.1` / `5 922.1` |
| Footprint | `3 053.8 m` east-west by `4 854.1 m` north-south |
| Bounding box | `x −1 862.9 … 1 190.9`, `z −570.0 … 4 284.1` |

The loop closes. Mixed turns clear the `25%` design target on the
whole lap and on the inner bench. Clearance clears the `25 m` error
floor. The longest straight stays under the desert `2 500 m` cap.

### Corner easements

Every tight arc with `R < 120 m` is immediately flanked by same-sign
easement arcs. `R_ease >= 1.8 × R` and `R_ease <= 400 m`.

| Tight R (m) | Ease R (m) | `1.8 × R` | Where |
| --- | --- | --- | --- |
| 100.0 | 180.0 | 180.0 | Ash-to-west turn, steps `14–16` |
| 92.0 | 168.0 | 165.6 | West-to-flank, portal, inner, far-flank, return, finish turns |
| 90.0 | 162.0 | 162.0 | Inner west-to-north and north-to-east turns |

## Path atlas

Distances are horizontal PLAN metres. Sightlines are from the saddle.

| Distance (m) | Place | What the rider sees |
| --- | --- | --- |
| `0` | Ash start | Flat launch; cone weenie dead ahead |
| `1 964` | West ash | Cone on the right; ash plain opening west |
| `3 884` | West-flank toe | Outer ash wall rising; climb begins |
| `5 222` | Portal approach | Stone mouth of the West Bore; ash slope falling away behind |
| `5 398` | West Bore entry | Portal beat; road enters the cone |
| `5 526` | West Bore interior | Enclosed tube; mild `+1.60%`; sconces keep the road readable |
| `5 654` | West Bore exit | Inner portal beat; crater bench and lake open |
| `5 726` | Inner release | Lake below on the right; far rim ahead |
| `6 475` | West bench | Mixed kinks; lake stays inside; rim wall on the left |
| `6 667` | North bench | Eastbound; lake on the right; East Bore portal growing ahead |
| `7 528` | Crest | Highest bench; lake panorama; `|grade|` near `0%` |
| `7 656` | East Bore entry | Portal beat; road re-enters the far wall |
| `7 752` | East Bore interior | Enclosed tube; mild `−1.80%`; road stays lit |
| `7 848` | East Bore exit | Outer portal beat; far flank and ash plain open |
| `8 134` | Far-flank head | Descent starts; cone wall on the right |
| `10 000` | Far-flank mid | Open descent; ash plain below |
| `12 947` | South ash | Westbound return; finish cone still north |
| `14 100` | Finish straight | Flat run north into the arch |
| `14 547` | Line | Close |

Tunnel interiors are visual beats, not dead tubes. Both galleries
hold mild grade so the trainer stays honest and the rider can still
read the road. Portal mouths count as ride-time beats.

Crater sightlines: from the inner bench the lake sits inside the
road, the far rim stands across the water, and the next portal is
staged in the forward cone. The inner circuit never becomes a
single-sign oval.

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W where the ash allows, and inside the
`120 s` desert-highway dead-stretch target.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Ash launch | `0–1 964 m` | Flat start, sprint, cone weenie | Open ash | `desert_watertower` |
| 2. West ash | `1 964–3 884 m` | West traverse, cone growing | Open ash | `cactus`; `wreck` |
| 3. Ash Slope | `3 884–5 398 m` | Outer climb to the west portal | Ash cut, then portal | `ruin`; portal mouth |
| 4. West Bore | `5 398–5 726 m` | Mild through-cone bore and inner release | `rock-tunnel` compression, then crater release | Inner portal; lake |
| 5. Crater bench | `5 726–7 656 m` | Mixed inner circuit, lake sightlines | Inner wall cut, lake open | `lookout_tower`; `rim_cairn` |
| 6. East Bore and far flank | `7 656–12 750 m` | Mild exit bore, far-flank descent | Tunnel, then open descent | Outer portal; `cactus_b` |
| 7. Ash return | `12 750–14 547 m` | South ash, finish straight | Open ash | `desert_watertower`; finish arch |

Act 1 puts the cone in the start sightline. Act 5 holds a crest
breather of `|grade| <= 3%` from `5 654 m` to `7 656 m` before the
east bore and the descent.

## Elevation and grade

Closed-loop datum is the ash line. Crest `139.68 m` at `7 528.3 m`.
The Ash Slope from `3 884.1 m` (`40.86 m`) to `5 398.1 m`
(`125.32 m`) gains `84.5 m` on a staircase: `+6.40%`, breather,
`+8.20%`, breather, `+8.40%`, breather, then ease into the portal.
West Bore holds `+1.60%`. East Bore holds `−1.80%`. The far-flank
floor is `−5.80%`.

```text
3D m    grade
    0   .......... ash launch, watertower weenie
 1964   #......... west ash traverse
 3884   ###....... Ash Slope toe
 4100   ######.... stair +6.40%
 4240   ###....... stair breather
 4520   ########.. stair +8.20%
 4660   ###....... stair breather
 4960   ########.. stair +8.40%
 5100   ###....... portal ease
 5398   ##........ West Bore +1.60%
 5654   ##........ inner portal, crater release
 7528   .......... crater crest 139.68 m
 7656   ##........ East Bore −1.80%
 7936   ####...... far-flank descent opens
 8632   ######.... −5.80% floor
12750   #......... south ash return
14099   .......... finish straight
14547   .......... line
```

Knots below are the generator elevation table. Grade is the 20 m
windowed sample at that distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 200.0 | 0.00 | +0.00 |
| 380.0 | 0.00 | +0.20 |
| 800.0 | 1.68 | +0.55 |
| 1 200.0 | 4.48 | +0.80 |
| 1 600.0 | 8.08 | +0.90 |
| 1 963.6 | 11.35 | +1.00 |
| 2 400.0 | 16.15 | +1.25 |
| 2 900.0 | 23.15 | +1.60 |
| 3 400.0 | 32.15 | +1.80 |
| 3 884.1 | 40.86 | +4.10 |
| 4 100.1 | 54.68 | +4.80 |
| 4 240.1 | 59.16 | +5.70 |
| 4 520.1 | 82.12 | +5.60 |
| 4 660.1 | 86.32 | +5.70 |
| 4 960.1 | 111.52 | +5.90 |
| 5 100.1 | 116.28 | +3.70 |
| 5 222.1 | 121.16 | +3.50 |
| 5 318.1 | 124.04 | +2.30 |
| 5 398.1 | 125.32 | +1.60 |
| 5 654.1 | 129.42 | +1.55 |
| 5 726.1 | 130.50 | +1.15 |
| 6 000.1 | 132.70 | +0.70 |
| 6 400.1 | 135.10 | +0.55 |
| 6 800.1 | 137.10 | +0.45 |
| 7 200.1 | 138.70 | +0.35 |
| 7 528.3 | 139.68 | +0.05 |
| 7 656.3 | 139.42 | −1.00 |
| 7 848.3 | 135.96 | −1.65 |
| 7 936.3 | 134.64 | −2.81 |
| 8 200.0 | 123.80 | −4.73 |
| 8 600.0 | 102.40 | −5.57 |
| 9 000.0 | 79.20 | −5.75 |
| 9 400.0 | 56.40 | −5.50 |
| 9 800.0 | 35.20 | −4.70 |
| 10 200.0 | 18.80 | −3.35 |
| 10 600.0 | 8.40 | −1.95 |
| 11 000.0 | 3.20 | −0.93 |
| 11 400.0 | 1.00 | −0.36 |
| 11 800.0 | 0.30 | −0.12 |
| 12 200.0 | 0.08 | −0.03 |
| 12 749.8 | 0.00 | −0.01 |
| 13 739.7 | 0.00 | +0.00 |
| 14 099.7 | 0.00 | +0.00 |
| 14 547.1 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `139.7 m` | pass |
| Crest `139.68 m` | pass |
| Windowed grade `−5.80%` to `+8.40%` | pass |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`14 320–200 m`) |
| West Bore mild | pass (`+1.60%` through the gallery) |
| East Bore mild | pass (`−1.80%` through the gallery) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`5 654–7 656 m`) |
| No `R < 55 m` | pass (min `R 90 m`) |
| Descent never enters `R < 55 m` steeper than `−7%` | pass |

Climb signature: **staircase** on the outer ash, then a mild bore
and a gentle inner bench. The generator smooths joins. Do not store
`grade` beside the baked `centerline`.

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below are planning estimates from the elevation knots, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Ash launch | `0–1 964 m` | `3.90 min` | `190–210 W` through the sprint, then settle |
| 2. West ash | `1 964–3 884 m` | `4.27 min` | `200–220 W` tempo |
| 3. Ash Slope | `3 884–5 398 m` | `6.65 min` | `210–240 W` seated; threshold `250–270 W` on the `+8.4%` pitch |
| 4. West Bore | `5 398–5 726 m` | `0.76 min` | `180–200 W`; keep cadence; read the road |
| 5. Crater bench | `5 726–7 656 m` | `3.68 min` | `200–220 W` tempo |
| 6. East Bore | `7 656–7 936 m` | `0.43 min` | `160–190 W` |
| 7. Far-flank descent | `7 936–12 750 m` | `6.37 min` | `160–200 W`; the trainer will not brake |
| 8. Ash return | `12 750–14 547 m` | `3.15 min` | `200–230 W` to the arch |
| **Lap** | **`14 547 m`** | **`29.20 min`** | **seated climb, mild interior, controlled descent** |

200 W speeds sit near `34 km/h` on the ash, `12 km/h` on the
`+8.4%` stair, `32 km/h` in the mild bores, and `55 km/h` on the
`−5.8%` drop.

Two laps at the suggested powers is a one-hour indoor session. Hold
the Ash Slope; use the bores and the bench as the recoveries.

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `ash_plain_sprint` | Ash Plain Sprint | sprint | `80–340 m` | — |
| `ash_slope_climb` | Ash Slope | climb | `2 900.0–7 528.3 m` | Cat 3 |
| `ash_return_sprint` | Ash Return Sprint | sprint | `14 100–14 480 m` | — |

Ash Slope covers the outer climb, the West Bore, and the inner
bench to the crest. The descent stays unnamed: `named_segments`
kinds are `climb` and `sprint`.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Brief single-sided `parapet` on the inner-bench overlook only.
`cut_side` is the cone wall; the lake and the ash plain stay on the
open side. Crowds stay `none`.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `ash_launch` | 0.0 | 380.0 | `open` | `none` | 0.45 | `none` | `none` |
| `ash_north` | 380.0 | 1 963.6 | `open` | `none` | 0.55 | `none` | `none` |
| `west_ash` | 1 963.6 | 3 884.1 | `open-left` | `right` | 0.55 | `none` | `none` |
| `ash_slope` | 3 884.1 | 5 222.1 | `open-left` | `right` | 0.50 | `none` | `none` |
| `west_portal` | 5 222.1 | 5 398.1 | `canyon-cut` | `both` | 0.30 | `none` | `none` |
| `west_bore` | 5 398.1 | 5 654.1 | `canyon-cut` | `both` | 0.10 | `none` | `none` |
| `inner_release` | 5 654.1 | 5 917.7 | `open-right` | `left` | 0.40 | `none` | `none` |
| `west_bench` | 5 917.7 | 6 666.6 | `open-right` | `left` | 0.40 | `none` | `none` |
| `north_bench` | 6 666.6 | 7 400.0 | `open-right` | `left` | 0.35 | `none` | `none` |
| `crest_overlook` | 7 400.0 | 7 620.0 | `open-right` | `left` | 0.30 | `none` | `parapet` |
| `east_portal` | 7 620.0 | 7 656.3 | `canyon-cut` | `both` | 0.30 | `none` | `none` |
| `east_bore` | 7 656.3 | 7 848.3 | `canyon-cut` | `both` | 0.10 | `none` | `none` |
| `far_flank` | 7 848.3 | 12 749.8 | `open-left` | `right` | 0.50 | `none` | `none` |
| `south_ash` | 12 749.8 | 14 099.7 | `open` | `none` | 0.50 | `none` | `none` |
| `ash_finish` | 14 099.7 | 14 547.121 | `open` | `none` | 0.45 | `none` | `none` |

The crest `parapet` is the `220.0 m` `crest_overlook` span only, on
the lake-side overlook. Scatter density drops in the bores and on
the inner bench.

## Landmarks

Pins use volcanic kit ids backed by real CC0 Blender models under
`godot/assets/penguin-pass/models/`. One hero per act sits in the
forward cone. Portal mouths are gallery beats, not landmark pins.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `cinder_cone` | 160.0 | `vista` | 48.0 | 28.0 | false | Act 1 volcanic cone flank weenie on launch |
| `rim_cairn` | 340.0 | `left` | 14.0 | 8.0 | false | Ash-plain launch survey cairn |
| `cinder_field` | 1 050.0 | `left` | 22.0 | 16.0 | false | Ash-launch scoria & fumarole beat |
| `cinder_blocks` | 1 750.0 | `right` | 18.0 | 12.0 | false | West-turn volcanic outcrop |
| `cinder_field` | 2 550.0 | `left` | 22.0 | 16.0 | false | Act 2 west-ash hero |
| `cinder_blocks` | 3 350.0 | `right` | 18.0 | 12.0 | false | West-ash outlet-wash beat |
| `crater_rim` | 4 180.0 | `right` | 22.0 | 22.0 | false | Ash Slope lower breather bastion |
| `crater_rim` | 4 660.0 | `right` | 22.0 | 22.0 | false | Act 3 climb hero, cone side |
| `rim_cairn` | 5 120.0 | `left` | 14.0 | 8.0 | false | West Bore portal approach beacon |
| `crater_rim` | 5 800.0 | `left` | 20.0 | 22.0 | false | Inner crater release colonnade |
| `crater_observatory` | 6 480.0 | `left` | 24.0 | 16.0 | false | Act 5 west-bench observatory (`pp_lookout_tower` in basalt) |
| `rim_cairn` | 7 528.0 | `left` | 14.0 | 8.0 | false | Crest survey cairn & elevation beacon |
| `crater_rim` | 8 180.0 | `right` | 22.0 | 22.0 | false | East Bore outer release bastion |
| `cinder_blocks` | 9 350.0 | `right` | 18.0 | 12.0 | false | Far-flank mid-descent beat |
| `cinder_field` | 10 750.0 | `left` | 22.0 | 16.0 | false | Lower far-flank fumarole field |
| `cinder_blocks` | 11 600.0 | `right` | 18.0 | 12.0 | false | Lower flank pacing beat |
| `rim_cairn` | 12 350.0 | `left` | 14.0 | 8.0 | false | South ash transition cairn |
| `cinder_field` | 13 450.0 | `right` | 22.0 | 16.0 | false | South ash return beat |
| `cinder_cone` | 14 220.0 | `vista` | 48.0 | 28.0 | false | Act 7 finish cone sightline |
| `sign` | 14 360.0 | `left` | 12.0 | 4.0 | false | Finish milestone |

`rim_cairn` at `7 528.0 m` sits on the crest and satisfies climb-crest
payoff together with the breather.

Leave `cactus`, `adobe_row`, `adobe_square`, `mission_church`,
`oasis_palms`, `desert_watertower`, and `sandstone_arch` off this pack.
Redrock Caldera and Salt Basin own the Sonoran desert language.

## Crossings

Two `stone-arch` decks carry the carriageway over `crater_outlet` on
the west ash climb and over `crater_inlet` on the inner-west bench
straight.

| start_m | length_m | drop_m | style | surface | Where |
| --- | --- | --- | --- | --- | --- |
| `3224.5` | `11.6` | `3.2` | `stone-arch` | `smooth` | West ash climb over the outlet wash |
| `7002.5` | `11.6` | `3.2` | `stone-arch` | `smooth` | Inner west bench over the crater inlet |

Ride distances are on the baked lap. Deck grade stays within
`|grade| <= 3.5%` on the mild ash climb and inner bench.

## Galleries

Two `rock-tunnel` bores. Lengths are multiples of the `8 m` tunnel
bay. Both sit on straight PLAN runs. Distances below are horizontal
PLAN metres; the 3D bake may shift them by a few metres. Portals
are visual beats.

| Field | West Bore | East Bore |
| --- | --- | --- |
| `start_m` | `5 398.092` | `7 656.344` |
| `length_m` | `256.000` | `192.000` |
| `kind` | `rock-tunnel` | `rock-tunnel` |
| `open_side` | `right` (ignored for `rock-tunnel`) | `right` (ignored for `rock-tunnel`) |
| PLAN steps | `54` (`256 m` line) | `90` (`192 m` line) |
| Grade | `+1.60%` | `−1.80%` |
| Entry pose | `(−1 405.62, 3 404.50)`, heading `0°` | `(204.21, 4 284.09)`, heading `0°` |
| Exit pose | `(−1 149.62, 3 404.50)`, heading `0°` | `(396.21, 4 284.09)`, heading `0°` |

Reuse `pp_rock_tunnel_portal` and `pp_rock_tunnel_bay`. These are
through-cone bores, not Millbrook or Redrock underpasses, and not
avalanche sheds. `pp_avalanche_gallery_bay` stays off this course.

Gallery interiors stay excluded from the terrain roadbed, as on the
shipped tunnels. Terrain fills the cone over the tube and meets the
portal wing-walls.

## Rivers

The crater holds water. One flat `water_table_y` of `−4.80`. The
ash road at `0.00 m` sits `4.80 m` above that plane. The inner
bench at `~130–140 m` looks down into the bowl.

Do **not** run a long narrow channel parallel to the inner bench.
Do **not** author river stubs beside a deck. Inlet and outlet run
world-length, downhill only, and join or leave the lake.

### `crater_inlet`

`width_m`: `6.0`. `depth_m`: `1.4`. Source on the north rim, falls
south into the lake. Join at `water_table_y` is a valid end.

| x | z | water_y |
| --- | --- | --- |
| −440.0 | 4 520.0 | 48.00 |
| −440.0 | 4 380.0 | 28.00 |
| −440.0 | 4 240.0 | 12.00 |
| −440.0 | 4 140.0 | 2.00 |
| −440.0 | 4 080.0 | −4.80 |

The north bench sits near `z = 4 192–4 284`. The inlet stays north
of the road and never climbs.

### `crater_outlet`

`width_m`: `7.0`. `depth_m`: `1.6`. Leaves the lake on the south
side, runs south-west across the ash plain and the inner west bench,
and continues to the west world edge. The carriageway crosses it
twice on `stone-arch` decks (see Crossings).

| x | z | water_y |
| --- | --- | --- |
| −450.0 | 3 620.0 | −4.80 |
| −620.0 | 3 280.0 | −5.20 |
| −860.0 | 2 840.0 | −5.70 |
| −1 140.0 | 2 280.0 | −6.20 |
| −1 480.0 | 1 620.0 | −6.70 |
| −1 860.0 | 860.0 | −7.20 |
| −2 280.0 | 40.0 | −7.70 |

`water_y` never increases. Outlet leaves at `water_table_y` and
keeps falling.

**Engine gap (planning):** shipped `water_table_y` floods a valley
basin (Millbrook lake, Redrock oasis). A crater lake needs the
plane inside the bowl without drowning the ash plain or the outer
climb. That world slice lands before generator work. Until then,
keep ash relief above the table except in the two authored
channels. The PLAN, pins, and river waypoints do not wait on that
slice.

Terrestrial scatter stays above `water_table_y + 0.45 m`. No
floating levees. No underwater cactus.

## Cliffs, surfaces, branch roads

**Surfaces:** none. The lap is smooth asphalt.

**Branch roads:** none.

**Cliffs:** designed faces on the cone walls.

| start_m | length_m | side | toe_m | crest_m | crest_height_m | slope_limit | fade_m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 884.1 | 1 338.0 | `right` | 7.2 | 10.5 | 22.0 | 20.0 | 36.0 |
| 5 917.7 | 1 482.3 | `left` | 7.2 | 10.2 | 26.0 | 20.0 | 36.0 |
| 7 892.0 | 2 356.0 | `right` | 7.2 | 10.0 | 20.0 | 20.0 | 36.0 |

The first face carries the outer ash climb. The second carries the
inner rim wall. The third carries the far-flank descent, starting
`44 m` past the East Bore exit so its `36 m` along-road taper clears
the exit portal wing-walls. Matching zones keep the same cut sides.
Gallery spans stay clear of cliff toes on the carriageway.

## Models and kits

Crater Bore runs on [`godot/themes/volcanic.json`](../../godot/themes/volcanic.json)
(`ground_style: "cinder_ash"`) with real CC0 Blender volcanic models and
kits — zero desert saguaros and zero procedural scatter placeholders.

| Kit id | Role | Models |
| --- | --- | --- |
| `cinder_cone` | Act 1 & Act 7 volcanic cone flank vistas | `pp_crater_rim_rock`, `pp_basalt_column_a/b`, `pp_fumarole_vent`, `pp_cinder_block_a/b` |
| `crater_rim` | Ash Slope bastions, inner crater release, outer portal wall | `pp_crater_rim_rock`, `pp_basalt_column_a/b`, `pp_fumarole_vent`, `pp_cinder_block_a/b`, `pp_cinder_scrub_a` |
| `crater_observatory` | Act 5 inner-bench volcano observatory | `pp_lookout_tower`, `pp_rim_cairn`, `pp_basalt_column_a/b`, `pp_fumarole_vent`, `pp_cinder_block_a/b`, `pp_cinder_scrub_a` |
| `rim_cairn` | Launch, West Bore approach, crest summit, and return markers | `pp_rim_cairn`, `pp_basalt_column_b`, `pp_cinder_block_a/b`, `pp_rock_cobble_basalt`, `pp_cinder_scrub_a` |
| `cinder_field` | Ash-plain scoria & fumarole fields | `pp_cinder_block_a/b`, `pp_fumarole_vent`, `pp_rock_*_basalt`, `pp_cinder_scrub_a`, `pp_dead_bush_desert_*` |
| `cinder_blocks` | Roadside scoria & basalt outcrops | `pp_cinder_block_a/b`, `pp_basalt_column_b`, `pp_rock_*_basalt`, `pp_cinder_scrub_a` |
| `sign` | Finish milestone | `pp_milestone` |

Scatter on `volcanic.json` uses `pp_cinder_scrub_a`, `pp_cinder_block_a/b`,
`pp_basalt_column_a/b`, `pp_fumarole_vent`, `pp_crater_rim_rock`,
`pp_rock_*_basalt`, and `pp_dead_*_desert_*`. Authored cliffs on
`volcanic` place `pp_crater_rim_rock` basalt creases instead of alpine
granite. Tunnel corridors skip scatter and reuse `pp_rock_tunnel_portal`
and `pp_rock_tunnel_bay`.

## Engine, theme, and audio status

Crater Bore ships on `theme: "volcanic"` (`ground_style: "cinder_ash"`).

| Area | Shipped state |
| --- | --- |
| Ground & cliffs | `terrain.gdshader` `volcanic_mode` (`cinder_ash`) paints charcoal cinder ash, weathered scoria, and dual-scale triplanar `cliff_basalt` albedo + normal relief; authored cliffs place `pp_crater_rim_rock` creases |
| Through-bores | `rock-tunnel` galleries (`pp_rock_tunnel_portal` + `pp_rock_tunnel_bay`) at `+1.60%` and `−1.80%`; cliff tapers stay clear of both portal mouths |
| Crater lake | `water_table_y: -4.80` with downhill `crater_inlet` and `crater_outlet`, crossed by two `11.6 m` `stone-arch` decks |
| Horizon | Sculpted stratovolcano hero `pp_volcano_hero` (`rock_volcano_strata.png`, smooth U-encoded carbon-blackened crater interior) paired with a 3-plane billowing volcanic ash plume (`volcano_plume.gdshader`) |
| Audio | `desert` ambience bed (`desert-wind.ogg`, `desert-insects.ogg`) so no alpine birds or cowbells play on the cone |
| Meshes & kits | Real CC0 Blender models (`pp_cinder_block_a/b`, `pp_basalt_column_a/b`, `pp_crater_rim_rock`, `pp_fumarole_vent`, `pp_cinder_scrub_a`, `pp_rim_cairn`, `pp_volcano_hero`) composed in volcanic kits (`cinder_cone`, `cinder_field`, `cinder_blocks`, `crater_rim`, `rim_cairn`, `crater_observatory`) |

## Review gate status

Verified against [course-design.md](../course-design.md):

- `./x course-check --strict godot/routes/crater_bore/route.json`: **PASS** (0 errors, 0 warnings; `max dead 93.5 s`, `min clearance 174.8 m`, `2` crossings, world occupancy 0 errors).
- `./x course-shots crater_bore`: all 6 tour PNGs and review sheets generated cleanly with zero missing models, textures, or audio files.
- `CRATE=pp-theme ./x test` and `CRATE=pp-world-mesh ./x test` verify every `volcanic.json` scatter ID, horizon hero ID, audio loop, cliff texture, and Crater Bore kit prop resolves on disk.
