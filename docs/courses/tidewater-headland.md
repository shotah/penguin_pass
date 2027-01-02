# Tidewater Headland

> **Status:** Implemented (`courses/tidewater_headland/generate.rs`, `godot/routes/tidewater_headland/route.json`, `godot/themes/coast.json`, and coastal kits/models).

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

Working title **Tidewater Headland**. Proposed id `tidewater_headland`.
This is a new beach and tidewater ride: sand, tide, headland, and sea
horizon. No shipped loop is coastal. The plan is a closed lollipop
headland, not a biome reskin of Millbrook Crossing's lake Figure-8 and
not Lonely Road's inland prairie.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md),
[world.md](../world.md). Contributor sample `prairie_coast` in
[contribute-courses.md](../contribute-courses.md) is a farmland highway
idea and is not this course.

A later `courses/tidewater_headland/generate.rs` can copy the pack
fields, start pose, PLAN, elevation knots, zones, pins, crossing,
rivers, and cliffs from this file. Engine slices for a coastal sea
table and a `sea` horizon still land first. The course geometry itself
is fully specified.

## Ride story

The rider leaves a working harbour on a flat quay straight, with the
lighthouse already standing on the far headland. The road takes the
north strand: dune grass on the inland shoulder, wet sand and tide on
the sea side, and punchy rollers that keep cadence honest. At the neck
the corridor tightens into a dune cut, then the Headland Climb stairs
up a cliff shelf with the sea held open on the outside of every exposed
bend. The crest is a lighthouse balcony over the ocean. A carving cliff
descent drops back to the south strand, one last roller, and a tempo
run along the harbour wall into the finish arch. The lap is an indoor
tempo workout: rollers, one climb, and a sea horizon that stays in
view.

## Identity

| Field | Plan |
| --- | --- |
| Id | `tidewater_headland` |
| Name | Tidewater Headland |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `coast` (new; `beach` is the rejected alternate) |
| Mood | `cruising` |
| Bots | `true` |
| Arcade | `true` (default) |
| Training use | rollers / tempo with one climb |

**Mood `cruising`.** The lap is a tempo session with punchy strand
rollers and one seated climb. `energetic` belongs to the Figure-8 town
circuits and the jungle ring. `solitary` belongs to Lonely Road.

**Bots `true`.** A harbour launch and a beach-town promenade can hold a
small pace group. Draft on the rollers is part of the workout. Tuning
Loop keeps bots off so trainer speed checks stay clean; this course is
not a calibration loop.

A default indoor session is two or three laps at tempo, about 50–75
minutes, with the Headland Climb as the one hard effort.

## Roster distinctness

Each shipped loop is a different road. Tidewater Headland changes
planform, elevation signature, and act order together.

| Shipped loop | What it is | How Tidewater Headland differs |
| --- | --- | --- |
| Penguin Pass | Alpine grand tour, high col, snow ridge, canyon descent | Sea-level harbour datum, one coastal climb, no snow col, no alpine village |
| Millbrook Crossing | Alpine Figure-8 town and inland lake, grade-separated rock tunnel | Lollipop headland, ocean on the outside of exposed bends, no Figure-8, no lake basin, no tunnel crossing |
| Redrock Caldera | Desert Figure-8 oasis and mesa | Same Figure-8 rejection; sand here is tide and dune, not inland desert; no oasis lagoon |
| Lonely Road | Solitary inland prairie highway, gentle swells | Closed coastal lollipop, harbour town, real rollers, one cliff climb, bots on |
| Welcome to the Jungle | Tropical karst river-valley ring that starts on the crest and descends first | Starts at the harbour, climbs mid-lap, ocean table instead of a karst river |
| Tuning Loop | True-flat farmland calibration circuit | Rolling coastal workout with 175.6 m of ascent |

The contribute-courses sample id `prairie_coast` stays unused. That
sketch is a farmland coastal-arc highway. This course is a true beach
and tidewater ride.

Structural axes versus the roster:

1. **Planform:** lollipop headland (harbour stem, coastal candy, return
   stem). Not a Figure-8, not a prairie S-loop, not a crest-start ring.
2. **Elevation:** punchy strand rollers plus one staircase headland
   climb. Not a high col, not a single mesa hump, not a descent-first
   valley, not prairie swells.
3. **Act order:** harbour launch, north-strand rollers, headland climb,
   lighthouse crest, cliff descent, harbour return.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `11 407.235 m` |
| Total ascent | `175.6 m` (equals the descent) |
| Start elevation | `0.00 m` at the harbour line |
| Crest elevation | `127.40 m` at `6 120 m` |
| Grade | `−6.80%` to `+6.83%` |
| Sea `water_table_y` | `−3.60 m` (harbour road sits `3.60 m` above the tide plane) |
| Start / finish flat | `|grade| <= 0.5%` from `11 200 m` through `200 m` |
| Longest straight | `839.075 m` wrapped start/finish (`439.075 + 400.000`) |
| Minority turn share | `37.64%` (`548.0°` left / `908.0°` right) |
| Minimum plan clearance | `172.4 m` |
| Stem clearance | `701.0 m` between north and south strands |
| Headland horseshoe | compound `160 → 78 → 160 m` |
| 200 W lap (default rider) | `24.32 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Proposed order `16` does not collide. Copy these root fields
onto `route.json`.

| Field | Value |
| --- | --- |
| `name` | `Tidewater Headland` |
| `description` | `An 11.4 km coastal lollipop: harbour quay, tidewater strand rollers, one headland climb to a lighthouse crest, and a cliff descent back to the finish.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `coast` |
| `mood` | `cruising` |
| `bots` | `true` |
| `arcade` | `true` |
| `horizon_bearing_rad` | `-0.113` |
| `water_table_y` | `-3.60` |
| `catalog.builtin` | `true` |
| `catalog.order` | `16` |
| `records_key` | `route:tidewater_headland` |
| `badge_id` | `tidewater_headland` |
| `layout_seed` | `7` |

`horizon_bearing_rad` points from the start toward the lighthouse on
the headland (`atan2(z, x)` of the crest pin, from `+X` toward `+Z`).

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

The rider launches east along the harbour quay. Sea sits on the left
(north) of the outbound strand and on the left (south) of the return
strand.

## Planform

**Lollipop headland.** A closed loop with a harbour stem, a coastal
candy around the tip, and a return stem. The candy is the headland
circuit. The two stems stay separate roads so the lap never reuses the
same carriageway.

Travel order, clockwise around the headland:

1. Harbour launch heading east on the north quay. Sea on the left
   (north).
2. North strand rollers, still sea-left, with inland dune-nose kinks
   that flip turn sign.
3. Neck compression into the headland.
4. Headland Climb on a cliff shelf. Exposed bends keep the sea on the
   outside.
5. Tip sweep around the lighthouse. Sea remains seaward.
6. Cliff descent to the south strand. Riding west, sea is on the left
   (south).
7. South roller, harbour wall, finish.

The lap is clockwise, so right turns dominate. Sea stays on the left.
An exposed coastal bend is a **right** turn: the road bows inland and
the ocean sits on the outside of the curve. Left turns are inland
dune-nose kinks and harbour corrections. Minority share is `37.64%`.
No single-sign oval. No parallel switchback comb. The only `R < 120 m`
bend is the `78 m` horseshoe, flanked by `160 m` easements of the same
sign (`1.8 × 78 = 140.4 m`).

```text
                         N   sea / tide
                 ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
      harbour     north strand rollers
      town   *====~~~~====~~~~====~~~~====+
      launch |                            |
             |                       .----'   headland
             |                      /   tip
             |                     |    lighthouse
             |                      \____
             |                           \
      return +====~~~~====~~~~====~~~~==='
                 south cliff descent / roller
                 ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
                         S / E   sea
```

Harbour at the origin, headland pointing east, north strand near
`z = +1 450 m`, south strand near `z = −925 m`.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 400.000 | — | — | 0.000 |
| 2 | arc | 260.0 | +32.0 | +0.558505 | 400.000 |
| 3 | line | 151.200 | — | — | 545.211 |
| 4 | arc | 195.0 | −34.0 | −0.593412 | 696.411 |
| 5 | line | 141.120 | — | — | 812.127 |
| 6 | arc | 182.0 | +34.0 | +0.593412 | 953.247 |
| 7 | line | 127.008 | — | — | 1061.248 |
| 8 | arc | 188.0 | +30.0 | +0.523599 | 1188.256 |
| 9 | line | 134.400 | — | — | 1286.692 |
| 10 | arc | 198.0 | −30.0 | −0.523599 | 1421.092 |
| 11 | line | 120.960 | — | — | 1524.765 |
| 12 | arc | 215.0 | −38.0 | −0.663225 | 1645.725 |
| 13 | line | 149.520 | — | — | 1788.318 |
| 14 | arc | 196.0 | +38.0 | +0.663225 | 1937.838 |
| 15 | line | 134.568 | — | — | 2067.830 |
| 16 | arc | 180.0 | +28.0 | +0.488692 | 2202.398 |
| 17 | line | 129.360 | — | — | 2290.363 |
| 18 | arc | 202.0 | −28.0 | −0.488692 | 2419.723 |
| 19 | line | 116.424 | — | — | 2518.439 |
| 20 | arc | 220.0 | −34.0 | −0.593412 | 2634.863 |
| 21 | line | 142.800 | — | — | 2765.413 |
| 22 | arc | 188.0 | +34.0 | +0.593412 | 2908.213 |
| 23 | line | 128.520 | — | — | 3019.775 |
| 24 | arc | 190.0 | +26.0 | +0.453786 | 3148.295 |
| 25 | line | 126.000 | — | — | 3234.514 |
| 26 | arc | 206.0 | −26.0 | −0.453786 | 3360.514 |
| 27 | line | 113.400 | — | — | 3453.994 |
| 28 | arc | 230.0 | −28.0 | −0.488692 | 3567.394 |
| 29 | line | 117.600 | — | — | 3679.793 |
| 30 | arc | 210.0 | −40.0 | −0.698132 | 3797.393 |
| 31 | line | 100.800 | — | — | 3944.001 |
| 32 | arc | 188.0 | −38.0 | −0.663225 | 4044.801 |
| 33 | line | 94.080 | — | — | 4169.487 |
| 34 | arc | 160.0 | −24.0 | −0.418879 | 4263.567 |
| 35 | arc | 78.0 | −48.0 | −0.837758 | 4330.588 |
| 36 | arc | 160.0 | −24.0 | −0.418879 | 4395.933 |
| 37 | line | 102.480 | — | — | 4462.954 |
| 38 | arc | 185.0 | +20.0 | +0.349066 | 4565.434 |
| 39 | line | 92.400 | — | — | 4630.011 |
| 40 | arc | 180.0 | +30.0 | +0.523599 | 4722.411 |
| 41 | arc | 198.0 | +30.0 | +0.523599 | 4816.658 |
| 42 | line | 184.800 | — | — | 4920.331 |
| 43 | arc | 190.0 | −22.0 | −0.383972 | 5105.131 |
| 44 | line | 126.000 | — | — | 5178.086 |
| 45 | arc | 175.0 | +22.0 | +0.383972 | 5304.086 |
| 46 | line | 117.600 | — | — | 5371.281 |
| 47 | arc | 200.0 | +18.0 | +0.314159 | 5488.881 |
| 48 | line | 122.640 | — | — | 5551.713 |
| 49 | arc | 180.0 | −18.0 | −0.314159 | 5674.353 |
| 50 | line | 401.520 | — | — | 5730.902 |
| 51 | arc | 200.0 | −36.0 | −0.628319 | 6132.422 |
| 52 | line | 99.120 | — | — | 6258.085 |
| 53 | arc | 175.0 | +14.0 | +0.244346 | 6357.205 |
| 54 | line | 94.080 | — | — | 6399.966 |
| 55 | arc | 215.0 | −44.0 | −0.767945 | 6494.046 |
| 56 | line | 105.840 | — | — | 6659.154 |
| 57 | arc | 200.0 | −24.0 | −0.418879 | 6764.994 |
| 58 | line | 114.240 | — | — | 6848.770 |
| 59 | arc | 200.0 | −30.0 | −0.523599 | 6963.010 |
| 60 | line | 139.440 | — | — | 7067.729 |
| 61 | arc | 186.0 | +30.0 | +0.523599 | 7207.169 |
| 62 | line | 125.496 | — | — | 7304.559 |
| 63 | arc | 184.0 | +28.0 | +0.488692 | 7430.055 |
| 64 | line | 132.720 | — | — | 7519.974 |
| 65 | arc | 196.0 | −28.0 | −0.488692 | 7652.694 |
| 66 | line | 119.448 | — | — | 7748.478 |
| 67 | arc | 218.0 | −36.0 | −0.628319 | 7867.926 |
| 68 | line | 147.840 | — | — | 8004.899 |
| 69 | arc | 200.0 | +36.0 | +0.628319 | 8152.739 |
| 70 | line | 133.056 | — | — | 8278.403 |
| 71 | arc | 178.0 | +26.0 | +0.453786 | 8411.459 |
| 72 | line | 127.680 | — | — | 8492.233 |
| 73 | arc | 194.0 | −26.0 | −0.453786 | 8619.913 |
| 74 | line | 114.912 | — | — | 8707.947 |
| 75 | arc | 208.0 | −32.0 | −0.558505 | 8822.859 |
| 76 | line | 142.800 | — | — | 8939.028 |
| 77 | arc | 188.0 | +32.0 | +0.558505 | 9081.828 |
| 78 | line | 128.520 | — | — | 9186.827 |
| 79 | arc | 186.0 | +24.0 | +0.418879 | 9315.347 |
| 80 | line | 124.320 | — | — | 9393.259 |
| 81 | arc | 198.0 | −24.0 | −0.418879 | 9517.579 |
| 82 | line | 219.408 | — | — | 9600.517 |
| 83 | arc | 208.0 | −46.0 | −0.802851 | 9819.925 |
| 84 | line | 112.560 | — | — | 9986.918 |
| 85 | arc | 182.0 | +16.0 | +0.279253 | 10099.478 |
| 86 | line | 102.480 | — | — | 10150.302 |
| 87 | arc | 218.0 | −48.0 | −0.837758 | 10252.782 |
| 88 | line | 176.700 | — | — | 10435.413 |
| 89 | arc | 200.0 | −102.0 | −1.780236 | 10612.113 |
| 90 | line | 439.075 | — | — | 10968.160 |

PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / harbour | `0` | `(0.00, 0.00)`, heading `0°` |
| Neck | `3 797.4` | `(3 239.2, 1 450.9)`, heading `4°` |
| Climb / horseshoe | `4 263.6` | `(3 555.0, 1 161.4)`, heading `−74°` |
| Crest straight | `5 730.9–6 132.4` | southbound east face |
| South strand | `6 963.0` | `(2 556.8, −924.6)`, heading `180°` |
| Harbour return | `9 819.9` | `(−137.3, −784.8)`, heading `180°` |

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `0` along the PLAN above:

| Check | Result |
| --- | --- |
| End position | `(−0.000006, 0.000768)` |
| Close gap | `0.000768 m` |
| End heading | `0.000000°` |
| Horizontal length | `11 407.235 m` |
| Left / right | `548.0°` / `908.0°` |
| Minority share | `37.64%` |
| Longest straight | `839.075 m` wrapped |
| Straight CV | `0.773` |
| Minimum radius | `78.0 m` |
| Plan clearance (`> 200 m` along-track) | `172.4 m` at `4 263.6` / `4 464.9` |
| Stem clearance | `701.0 m` |
| Footprint | `4 200.3 m` east-west by `2 376.1 m` north-south |
| Bounding box | `x −639.1 … 3 561.2`, `z −924.6 … 1 451.4` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor and the `80 m` stem target.

## Path atlas

Stations sit every `400–800 m`, plus every PLAN mark. Headings come
from a turtle-walk of the written PLAN; those PLAN numbers stay as
authored. Grade is the elevation-knot table, interpolated at the
station. Enclosure follows the zone spans. Sea stays on the left for
the whole lap. Forward-cone sightlines use the `±25°` cone: harbour,
strand, lighthouse, stacks, finish.

| Distance (m) | Heading | Grade | Enclosure | Sea | Forward-cone sightline |
| --- | --- | --- | --- | --- | --- |
| `0` | `0°` | `+0.00%` | `village-lane` | left | Lighthouse on the headland; harbour front; north strand and stacks; finish is the launch line |
| `600` | `32°` | `+0.50%` | `open-left` | left | North strand and cove stacks ahead; lighthouse off the right beam after the quay left |
| `1 200` | `35.6°` | `+4.09%` | `open-left` | left | Beach huts and cove stacks on the first roller; sea open left |
| `1 800` | `−6°` | `−0.07%` | `open-left` | left | Climb stacks on the headland; lighthouse just off the right cone |
| `2 400` | `60°` | `−1.82%` | `open-left` | left | Cove stacks at the roadside; dune grass inland; sea left |
| `3 000` | `26.0°` | `+4.10%` | `open-left` | left | Second hut cluster ahead; north dune closing toward the neck |
| `3 797.4` | `4°` | `+2.60%` | `canyon-cut` | left | Neck compression: dune walls both sides; harbour, lighthouse, and stacks leave the cone |
| `4 263.6` | `−74.0°` | `+3.62%` | `open-left` | left | Horseshoe onto the cliff shelf; sea opens left; lighthouse still just off the right cone |
| `4 800` | `−125.3°` | `+6.76%` | `open-left` | left | Climb balcony: south stacks and the south strand across the headland |
| `5 300` | `−112°` | `+5.52%` | `open-left` | left | South stacks down the east face; lighthouse just off the left cone |
| `5 730.9` | `−90°` | `+3.00%` | `open-left` | left | Crest straight opens: lighthouse dead ahead; south stacks on the left |
| `6 132.4` | `−90°` | `+0.13%` | `open-left` | left | Lighthouse balcony; sea panorama left; crest breather |
| `6 540` | `−124.3°` | `−5.67%` | `open-left` | left | Descent stacks on the left; cliff drop; lighthouse behind |
| `6 963` | `180°` | `−6.80%` | `open-left` | left | South strand and huts; harbour and finish far ahead on the westbound wall |
| `7 600` | `−152°` | `−5.10%` | `open-left` | left | South strand rollers; harbour still off the right shoulder |
| `8 200` | `157.5°` | `−0.42%` | `open-left` | left | Harbour front and finish back in the cone; south roller easing |
| `8 800` | `180°` | `−2.53%` | `open-left` | left | Return harbour front ahead; south huts behind; sea left |
| `9 400` | `−156°` | `−1.28%` | `open-left` | left | Harbour wall; finish still around the inland bend |
| `9 819.9` | `180°` | `−0.77%` | `village-lane` | left | Harbour return quay; finish arch still off the right, around the head of the harbour |
| `10 400` | `111.3°` | `−0.36%` | `village-lane` | left | Return harbour front on the quay; finish still turning in |
| `10 900` | `19.5°` | `−0.16%` | `village-lane` | left | Finish arch, harbour front, north strand and stacks; lighthouse just off the right cone |
| `11 407.2` | `0°` | `+0.00%` | `village-lane` | left | Finish line: same harbour cone as the launch; lighthouse on the headland |

From the saddle the lap reads as a lollipop. The quay launch is a flat
harbour lane with the lighthouse already on the far headland. The north
strand then holds sea-left: wet sand and tide outside, dune grass
inland, rollers under the wheels. At the neck the corridor compresses
into a dune cut and the heroes drop out of the cone. The Headland Climb
releases onto a cliff balcony with the sea held open on the left of
every exposed bend. The crest is a lighthouse panorama over the ocean.
The south descent carves the cliff back to the south strand, sea still
left, and the harbour return runs the wall into the finish arch.

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Harbour launch | `0–1 100 m` | Flat quay, creek bridge, sprint, first sight of the lighthouse | `village-lane` harbour, then open quay | `harbour_front`; `lighthouse` vista |
| 2. North strand | `1 100–3 800 m` | Tempo rollers along the tide line | Open strand; brief dune-cut at each roller crest | `beach_huts`; `headland_rocks` |
| 3. Headland Climb | `3 800–6 040 m` | Neck, staircase climb, cliff shelf | Dune-cut enclosure, then cliff balcony release | `headland_rocks`; `lighthouse` growing ahead |
| 4. Crest | `6 040–6 360 m` | Lighthouse saddle, sea panorama | Open crest, `|grade| <= 3%` | `lighthouse` |
| 5. Cliff descent and south strand | `6 360–9 820 m` | Fast eased descent, one south roller | Open cliff outside; rock-cut on the inland side | `headland_rocks`; south `beach_huts` |
| 6. Harbour return | `9 820–11 407 m` | Tempo run on the harbour wall into the finish | Open wall, then `village-lane` | `harbour_front`; finish arch |

Act 1 puts the lighthouse in the start sightline. Act 4 holds a crest
breather of `320 m` (`6 040–6 360 m`) before the descent steepens past
`−4%`.

## Elevation and grade

Closed-loop datum is the harbour line. Crest `127.40 m` at `6 120 m`.
Climb from `4 280 m` (`39.20 m`) to `6 120 m` (`127.40 m`) gains
`88.2 m`. The `+6.83%` stair is `4 680–4 920 m`. The `−6.80%` floor
runs `6 560–7 160 m`. Horseshoe grade stays near `+3.8%`.

```text
3D m    grade
    0   .......... harbour quay, creek bridge, sprint
  700   #......... false-flat quay to the strand
 1100   #####..... north roller 1
 1680   ####...... roller 1 recovery
 1900   #####..... north roller 2
 2520   #####..... roller 2 recovery
 2760   #####..... north roller 3
 3400   #####..... roller 3 recovery
 3800   ###....... neck / climb approach
 4280   ####...... horseshoe ease
 4680   #######... Headland Climb, +6.83% stair
 5400   #####..... upper ease
 6040   ##........ crest lead-in
 6120   .......... lighthouse crest
 6360   ###....... crest breather ends
 6560   #######... −6.80% cliff drop
 7160   #####..... descent eases
 8000   ###....... south strand
 8220   ####...... south roller
 8680   ###....... harbour wall
 9920   #......... return flatten
11240   .......... finish straight
```

Knots below are the generator elevation table. Grade is the 20 m
windowed sample at that distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 200.0 | 0.00 | +0.00 |
| 400.0 | 0.00 | +0.23 |
| 700.0 | 1.40 | +0.63 |
| 1 100.0 | 4.60 | +2.90 |
| 1 280.0 | 13.60 | +5.05 |
| 1 480.0 | 23.80 | +0.45 |
| 1 680.0 | 15.40 | −2.55 |
| 1 900.0 | 13.40 | +2.00 |
| 2 100.0 | 23.20 | +4.65 |
| 2 300.0 | 32.00 | −0.57 |
| 2 520.0 | 19.80 | −3.31 |
| 2 760.0 | 17.20 | +1.91 |
| 2 980.0 | 28.00 | +4.65 |
| 3 180.0 | 36.80 | −0.85 |
| 3 400.0 | 23.40 | −3.73 |
| 3 620.0 | 20.40 | +0.65 |
| 3 800.0 | 25.20 | +2.63 |
| 4 000.0 | 30.40 | +2.74 |
| 4 180.0 | 35.60 | +3.24 |
| 4 280.0 | 39.20 | +3.69 |
| 4 460.0 | 46.00 | +5.21 |
| 4 680.0 | 60.60 | +6.73 |
| 4 920.0 | 77.00 | +6.79 |
| 5 160.0 | 93.20 | +6.25 |
| 5 400.0 | 107.00 | +5.00 |
| 5 640.0 | 117.20 | +3.50 |
| 5 880.0 | 123.80 | +2.19 |
| 6 040.0 | 126.40 | +1.44 |
| 6 120.0 | 127.40 | +0.22 |
| 6 280.0 | 126.10 | −0.95 |
| 6 400.0 | 124.80 | −3.17 |
| 6 560.0 | 116.40 | −6.03 |
| 6 760.0 | 102.80 | −6.80 |
| 6 960.0 | 89.20 | −6.80 |
| 7 160.0 | 75.60 | −6.50 |
| 7 360.0 | 63.20 | −5.90 |
| 7 560.0 | 52.00 | −5.25 |
| 7 780.0 | 41.20 | −4.45 |
| 8 000.0 | 32.40 | −0.50 |
| 8 220.0 | 39.00 | −0.41 |
| 8 440.0 | 30.60 | −3.58 |
| 8 680.0 | 22.60 | −2.88 |
| 8 960.0 | 15.80 | −2.07 |
| 9 280.0 | 10.30 | −1.45 |
| 9 600.0 | 6.50 | −1.00 |
| 9 920.0 | 3.90 | −0.67 |
| 10 240.0 | 2.20 | −0.44 |
| 10 560.0 | 1.10 | −0.29 |
| 10 840.0 | 0.44 | −0.18 |
| 11 080.0 | 0.12 | −0.10 |
| 11 240.0 | 0.00 | −0.04 |
| 11 407.2 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `175.6 m` | pass |
| Crest `127.40 m` | pass |
| Windowed grade `−6.80%` to `+6.83%` | pass (`+6.83%` on `4 680–4 920 m`) |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`11 200–200 m`) |
| Harbour bridge deck `|grade| <= 3.5%` | pass (`0.00%` on `190–220 m`) |
| Dune runnel bridge deck `|grade| <= 3.5%` | pass (crest-release breather, ~`6 284–6 298 m` travel) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`6 040–6 360 m`) |
| No `R < 55 m` | pass (min `R 78 m`) |
| Descent never enters `R < 55 m` steeper than `−7%` | pass |

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below are planning estimates from the elevation knots, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Harbour launch | `0–1 100 m` | `2.19 min` | `220–280 W` through the sprint, then settle to `200 W` |
| 2. North strand | `1 100–3 800 m` | `6.18 min` | `240–280 W` on the rises, `180–200 W` on the recoveries |
| 3. Headland Climb | `3 800–6 040 m` | `8.43 min` | `240–270 W` seated tempo; do not spike the stairs |
| 4. Crest | `6 040–6 360 m` | `0.61 min` | `180–200 W` recover, keep cadence |
| 5. Descent and south strand | `6 360–9 820 m` | `4.26 min` | `160–200 W` on the drop, `230 W` on the south roller |
| 6. Harbour return | `9 820–11 407 m` | `2.64 min` | `200–240 W` tempo to the arch |
| **Lap** | **`11 407 m`** | **`24.32 min`** | **tempo with one climb** |

200 W speeds on this profile sit near `32 km/h` on the quay, `12 km/h`
on the `+6.8%` stair, and `65 km/h` on the `−6.8%` drop.

Two laps at the suggested powers is a one-hour indoor session. Three
laps is a long tempo day. The Headland Climb is the single threshold
block.

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `harbour_quay_sprint` | Harbour Quay Sprint | sprint | `80–380 m` | — |
| `headland_climb` | Headland Climb | climb | `4 280–6 120 m` | Cat 3 |
| `south_strand_dash` | South Strand Dash | sprint | `8 440–8 960 m` | — |

The north-strand rollers stay unnamed as a single climb: they are
repeated punch efforts inside Act 2, not one continuous ascent.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Brief single-sided `quay-wall` on the harbour waterfront. Brief
single-sided `parapet` on the crest overlook only. The crest breather
itself stays `6 040–6 360 m`; furniture does not follow that whole
span. `cut_side` is the inland / uphill side; sea stays on the open
side.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `harbour_launch` | 0.0 | 220.0 | `village-lane` | `none` | 0.55 | `high` | `quay-wall` |
| `harbour_launch_lane` | 220.0 | 420.0 | `village-lane` | `none` | 0.55 | `high` | `none` |
| `north_quay` | 420.0 | 1 100.0 | `open-left` | `right` | 0.85 | `normal` | `none` |
| `north_strand` | 1 100.0 | 3 200.0 | `open-left` | `right` | 1.00 | `low` | `none` |
| `north_dune` | 3 200.0 | 3 797.4 | `open-left` | `right` | 0.90 | `low` | `none` |
| `headland_neck` | 3 797.4 | 4 263.6 | `canyon-cut` | `both` | 0.70 | `low` | `none` |
| `headland_climb` | 4 263.6 | 5 730.9 | `open-left` | `right` | 0.65 | `low` | `none` |
| `crest_saddle` | 5 730.9 | 6 080.0 | `open-left` | `right` | 0.40 | `normal` | `none` |
| `crest_overlook` | 6 080.0 | 6 290.0 | `open-left` | `right` | 0.40 | `normal` | `parapet` |
| `crest_release` | 6 290.0 | 6 360.0 | `open-left` | `right` | 0.40 | `normal` | `none` |
| `cliff_descent` | 6 360.0 | 6 963.0 | `open-left` | `right` | 0.60 | `low` | `none` |
| `south_strand` | 6 963.0 | 9 200.0 | `open-left` | `right` | 1.00 | `low` | `none` |
| `south_harbour_wall` | 9 200.0 | 9 819.9 | `open-left` | `right` | 0.80 | `normal` | `none` |
| `harbour_return_quay` | 9 819.9 | 10 069.9 | `village-lane` | `none` | 0.55 | `high` | `quay-wall` |
| `harbour_finish` | 10 069.9 | 11 407.2 | `village-lane` | `none` | 0.50 | `high` | `none` |

`quay-wall` spans: launch `0–220 m` (`220 m`) and return
`9 819.9–10 069.9 m` (`250 m`). Cliff `parapet`: `6 080–6 290 m`
(`210 m`) on the lighthouse overlook. All three sit inside the
`100–250 m` brief-furniture band.

## Landmarks

Pins use the planned kit ids. `./x course-check --strict` needs those
kits on disk before a flagship pass; the generator can still copy the
table now. One hero per act sits in the forward cone.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `lighthouse` | 40.0 | `vista` | 0.0 | 18.0 | false | Act 1 weenie on the headland |
| `harbour_front` | 90.0 | `right` | 16.0 | 28.0 | false | Act 1 harbour hero, inland of the quay |
| `bunting` | 160.0 | `span` | 0.0 | 8.0 | false | Harbour colour over the sprint |
| `bridge` | 210.0 | `span` | 0.0 | 10.0 | false | Creek deck; crossing also authored below |
| `sign` | 520.0 | `left` | 12.0 | 4.0 | false | Quay milestone |
| `beach_huts` | 1 680.0 | `left` | 22.0 | 18.0 | false | Act 2 strand hero, sea side |
| `headland_rocks` | 2 480.0 | `left` | 26.0 | 16.0 | false | Cove rocks, sea side |
| `beach_huts` | 3 320.0 | `left` | 20.0 | 16.0 | false | Second hut cluster |
| `headland_rocks` | 4 480.0 | `left` | 24.0 | 18.0 | false | Act 3 climb hero, sea side |
| `lighthouse` | 5 200.0 | `vista` | 0.0 | 18.0 | false | Climb weenie |
| `lighthouse` | 6 180.0 | `left` | 28.0 | 22.0 | false | Act 4 crest hero, seaward of the balcony |
| `sign` | 6 200.0 | `right` | 12.0 | 4.0 | false | Crest milestone, inland |
| `headland_rocks` | 6 720.0 | `left` | 22.0 | 16.0 | false | Act 5 descent hero |
| `beach_huts` | 8 600.0 | `left` | 22.0 | 16.0 | false | South strand huts |
| `harbour_front` | 10 480.0 | `right` | 16.0 | 26.0 | false | Act 6 return hero |
| `sign` | 11 040.0 | `right` | 12.0 | 4.0 | false | Finish milestone |

`lighthouse` at `6 180 m` sits within `120 m` of the `6 120 m` crest
and satisfies climb-crest payoff together with the breather.

Reuse pins: `sign`, `bunting`, `bridge`. New kit pins: `harbour_front`,
`beach_huts`, `headland_rocks`, `lighthouse`.

## Crossings

Two stone-arch creek decks. Harbour deck sits on the start straight
(`step 1`, `400 m` line), grade `0.00%`. The `dune_runnel` deck sits on
the crest-release straight (PLAN step 52) over the southward runnel cut;
travel wet samples sit near `6 285–6 291 m` with `|grade| <= 3.5%` on
the deck.

### Harbour creek

| Field | Value |
| --- | --- |
| `start_m` | `203.0` (plan horizontal; mapped to travel at bake) |
| `length_m` | `14.0` |
| `drop_m` | `2.4` |
| `style` | `stone-arch` |
| `surface` | `wooden-boards` |

### Dune runnel

| Field | Value |
| --- | --- |
| `start_m` | `6 284.0` travel (crest-release straight; covers wet `6 285–6 291 m`) |
| `length_m` | `14.0` |
| `drop_m` | `2.0` |
| `style` | `stone-arch` |
| `surface` | `wooden-boards` |

No grade-separated Figure-8 crossing. No gallery.

## Rivers

Both creeks run downhill only and join the sea table. Do **not**
author a wide ocean river parallel to the strand.

### `harbour_creek`

`width_m`: `7.5`. `depth_m`: `1.6`. Source inland south of the quay,
crosses under the deck at `(210, 0)`, continues north until it joins
`water_table_y`.

| x | z | water_y |
| --- | --- | --- |
| 208.0 | −520.0 | −0.80 |
| 209.0 | −360.0 | −1.20 |
| 210.0 | −180.0 | −1.70 |
| 210.0 | −40.0 | −2.20 |
| 210.0 | 0.0 | −2.40 |
| 214.0 | 180.0 | −2.70 |
| 222.0 | 420.0 | −3.05 |
| 230.0 | 720.0 | −3.35 |
| 236.0 | 1 080.0 | −3.60 |

Join at `water_table_y` is a valid end. `water_y` never increases.

### `dune_runnel`

`width_m`: `5.5`. `depth_m`: `1.2`. Source inland of the crest,
falls south-east to the south sea.

| x | z | water_y |
| --- | --- | --- |
| 2 980.0 | −180.0 | 42.00 |
| 3 020.0 | −360.0 | 28.00 |
| 3 060.0 | −560.0 | 16.00 |
| 3 100.0 | −760.0 | 6.00 |
| 3 130.0 | −940.0 | −1.20 |
| 3 150.0 | −1 120.0 | −2.80 |
| 3 165.0 | −1 340.0 | −3.60 |

The crest road sits near `(3 113, −360)` at elevation `127 m`. The
runnel stays below adjacent ground and never climbs.

## Cliffs, galleries, surfaces, branch roads

**Galleries:** none. This course has no tunnel and no avalanche shed.

**Surfaces:** none beyond the crossing deck. The lap is smooth asphalt.
The bridge surface is `wooden-boards` on the crossing entry.

**Branch roads:** one optional harbour slip, not required for closure.

| Field | Value |
| --- | --- |
| `id` | `harbour_slip` |
| `start` pose | `(96.0, −18.0)`, heading `−1.5708` (south) |
| `length_m` | `42.0` |
| `width_m` | `3.6` |
| Note | Inland quay spur; keep the ribbon outside the `2.25 m` carriageway |

**Cliffs:** the headland shelf needs a designed sea-side face. On the
southbound climb and crest, sea is left.

| start_m | length_m | side | toe_m | crest_m | crest_height_m | slope_limit | fade_m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4 280.0 | 920.0 | `left` | 7.2 | 10.5 | 18.0 | 20.0 | 36.0 |
| 6 360.0 | 580.0 | `left` | 7.2 | 10.0 | 16.0 | 20.0 | 36.0 |

The first face carries the climb balcony. The second carries the upper
descent. Inland `cut_side` stays `right` in the matching zones.

## Kit composition

Each NEW kit lists planned mesh ids and layout.

| Kit id | Layout | Mesh ids |
| --- | --- | --- |
| `harbour_front` | `straight` | `pp_harbour_warehouse`, `pp_seawall`, `pp_boat_fishing`, `pp_boat_skiff` |
| `beach_huts` | `roadside` | `pp_beach_hut_a`, `pp_beach_hut_b`, `pp_dune_grass_a` |
| `headland_rocks` | `bend` | `pp_headland_rock_a`, `pp_headland_rock_b`, `pp_sea_stack_a` |
| `lighthouse` | `crest` | `pp_lighthouse`, `pp_headland_rock_a`, `pp_cliff_coast_a` |

Scatter and horizon meshes that are not kit pins: `pp_dune_grass_b`,
`pp_marram_clump`, `pp_coast_pine_a`, `pp_coast_pine_b`,
`pp_cliff_coast_b`, `pp_massif_coast_headland`, `pp_distant_isle`.

## Water

The ocean is one flat sea plane: `water_table_y: -3.60`. The harbour
road at `0.00 m` sits `3.60 m` above that plane. Strand shoulders,
dune toes, and the headland stay above `water_table_y + 0.45 m` except
in the two creek channels.

**Engine gap (planning):** shipped `water_table_y` floods a valley
basin (Millbrook lake, Redrock oasis). A coastal sea needs the plane on
the seaward side of the land without drowning inland hollows. That
world slice lands before generator work. Until then, keep inland relief
above the table except in the two creek cuts. The PLAN, pins, and
creek waypoints above do not wait on that slice.

Terrestrial scatter and harbour buildings stay above
`water_table_y + 0.45 m`. Boats, quay walls, and wet-sand props may sit
at the waterline.

## Models and kits

Reuse only what still reads as coast. Do not pin alpine `hut`, desert
`cactus` / saguaros, `oasis_palms`, jungle stilt kits, or Lonely Road
abandoned farmsteads.

**Reuse candidates** (existing kits / meshes):

| Id | Use |
| --- | --- |
| `bridge` | Harbour creek deck (`pp_bridge`) |
| `sign` | Harbour and crest milestones (`pp_milestone`) |
| `bunting` | Harbour start colour (`pp_bunting_span`) |
| `river_dock` | Only if a creek dock is staged; swap any willow for a coastal shade tree |
| `pp_dock_boat` | Harbour waterline, if the lake dock boat still reads |
| `pp_reeds` | Creek mouths only, not as dune grass |
| `pp_quay_wall` | Brief harbour furniture |
| start / finish arch | Existing gantry |

**Do not reuse:** `pp_hut`, `pp_saguaro_*`, `pp_palm_oasis_*`,
`pp_willow_*` as the coastal tree, jungle canopy, alpine pines as the
identity scatter, sandstone desert cliffs as the headland.

**NEW beach meshes** (one model, one later mesh-author pass each):

| Mesh id | Role |
| --- | --- |
| `pp_dune_grass_a` | Roadside marram / dune grass |
| `pp_dune_grass_b` | Second dune-grass silhouette |
| `pp_marram_clump` | Distant dune clump |
| `pp_coast_pine_a` | Wind-sculpted coastal pine |
| `pp_coast_pine_b` | Second coastal pine |
| `pp_lighthouse` | Headland hero |
| `pp_beach_hut_a` | Strand hut |
| `pp_beach_hut_b` | Second hut colourway / roof |
| `pp_harbour_warehouse` | Working harbour shed |
| `pp_seawall` | Short quay / wall module |
| `pp_boat_fishing` | Harbour fishing boat |
| `pp_boat_skiff` | Small tide skiff |
| `pp_headland_rock_a` | Headland boulder |
| `pp_headland_rock_b` | Second headland boulder |
| `pp_sea_stack_a` | Offshore stack |
| `pp_cliff_coast_a` | Coastal cliff crease |
| `pp_cliff_coast_b` | Second coastal cliff crease |
| `pp_massif_coast_headland` | Distant headland horizon |
| `pp_distant_isle` | Sea-horizon island |

**NEW kits:** `lighthouse`, `beach_huts`, `harbour_front`,
`headland_rocks`. Landmark pins in this file already use those ids.

Horizon hero on this course is the lighthouse on the headland, staged
in the start forward cone. Distant isles sit on the sea skyline, not
an alpine amphitheatre around the rider.

## New theme, ground, horizon, audio, climate

There is no beach or coast theme today. Shipped stems are `alpine`,
`desert`, `farmland`, and `jungle`. Tidewater Headland needs
`godot/themes/coast.json`.

| Theme field | Planning target |
| --- | --- |
| Stem | `coast` |
| `ground_style` | `coast_strand` (new; not `desert_sand`) |
| `climate` | `temperate`; `snow_becomes_dust: false`; no alpine `cold_above_m` snow band |
| `horizon.kind` | `sea` (new). Shipped kinds are `amphitheatre`, `mesa_volcano`, `ridge`, and `none` |
| `horizon.hero_id` | empty, or a distant isle; the lighthouse is a course landmark, not a mountain |
| `lint.max_straight_m` | `1500` (rolling / hills cap) |
| Water `deep_color` / `bank_color` | sea teal / wet-sand bank, from the draft palette below |
| Dock / shore | coastal shade tree (new) and `pp_reeds` at creek mouths only |
| Scatter altitude | roadside bands must cover ride elevations `0–128 m` |

**Draft travel-poster coastal palette.** Hex values are draft and need
a later [art-direction.md](../art-direction.md) lock. They are not
theme JSON yet.

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Sky zenith | `#2F6F9A` | Upper coastal sky |
| Sky horizon | `#D7E6EE` | Pale sea horizon |
| Distant sea haze | `#8FB4C4` | Far water and isle veil |
| Sea deep | `#1E6F86` | Offshore water |
| Sea shallow | `#4AA8B0` | Tide shallows, wet sand edge |
| Wet sand | `#C2A57A` | Tide line, harbour beach |
| Dry dune sand | `#D8BE8A` | Upper beach, dune faces |
| Dune grass | `#7A8F4A` | Marram, inland verge |
| Headland rock | `#8A8176` | Cliff, stacks, boulders |
| Harbour plaster | `#E6D3B0` | Town walls |
| Harbour roof | `#B85A3C` | Tile roofs |
| Lighthouse white | `#E8EEF2` | Tower shaft |
| Lighthouse band | `#C44536` | Daymark band |
| Cool shadow tint | `#2C4558` | Cliff shade, wet rock |

Scatter targets: dune grass and marram on the strand, coastal pine on
inland dunes, headland rocks and coastal cliff creases on the climb,
sea stacks offshore. No wheat, no saguaro, no kapok.

Audio gaps: no coastal bed ships today. Farmland still points at alpine
stems. Planning ids: `audio.ambience` `coast`, `wind_loop`
`coast-breeze`, `extra_loop` `coast-gulls`, plus a surf loop keyed to
distance from the sea table. `stream.ogg` currently follows authored
river edges and crossings, so the ocean plane would stay silent without
that extra layer. Cowbell stays off.

Climate and crowds: temperate coastal casual. Winter alpine parkas and
desert dust wardrobes do not belong on this quay. `CrowdClimate` may
need a coastal wardrobe slice before harbour spectators ship.

Atmosphere: clear coastal day, brighter horizon, light sea haze, wind
stronger than alpine valley breeze. Golden-hour shift can wait for the
art-direction lock.

## Design-rule checklist

Planning targets against [course-design.md](../course-design.md). The
generator still has to prove them with `./x course-check --strict`.

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `24.32 min` lap; climb `8.43 min`; beats `45–90 s` |
| Terrain-coherent routing | Harbour quay, strand, dune neck, cliff shelf, harbour return |
| Compression → release | Harbour lane, dune-cut neck, cliff balcony, crest, harbour return |
| Weenies and earned height | Lighthouse in the start cone; climb overlooks the strand |
| Distinct roster identity | Lollipop + rollers-and-climb + harbour-first acts |
| Mixed turns | `37.64%` minority share; right coastal bowls plus left inland kinks |
| Straight diversity | Longest `839.075 m`; `CV 0.773` |
| No switchback comb | One eased headland horseshoe, then a balcony |
| Corner easements | `78 m` horseshoe flanked by `160 m` arcs |
| Hairpin breathers | Horseshoe grade near `+3.8%`; `R 78 m` is outside the `< 75 m` hairpin gate |
| Safe descents | Floor `−6.80%`; min `R 78 m` |
| Varied climb signature | Staircase with a balcony, not one constant ramp |
| Crossing decks | Harbour creek and `dune_runnel` stone-arch decks on straights, `|grade| <= 3.5%` |
| Start / finish flat | `>= 150 m` of `|grade| <= 0.5%` straddling `0` |
| Crest payoff | `320 m` breather at the lighthouse |
| Plan clearance | `172.4 m`; stems `701.0 m` apart |
| Open outsides | Sea kept open on exposed coastal bends |
| Furniture restraint | Default `none`; quay-wall `220 m` / `250 m`; parapet `210 m` |
| Water downhill | Sea table plus two creeks that only fall |
| Scatter altitude | Bands cover `0–128 m` ride elevation |
| Review gate | Geometry is specified; theme, kits, and sea-table slice still land before a strict pass |

## Implementation order (later)

This file does not start that work. When a later session implements
the course, the order is:

1. World slice for a coastal sea table and a `sea` horizon kind.
2. Theme `coast`, `coast_strand` ground, palette lock, audio stems.
3. New meshes and kits.
4. Generator under `courses/tidewater_headland/`, then
   `godot/routes/tidewater_headland/route.json`.
5. `./x course-check --strict`, review sheets, `./x course-shots`, and
   a [course.md](../course.md) row.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[course.md](../course.md), [art-direction.md](../art-direction.md), or
any other doc. It does not register `tidewater_headland` in the picker.
