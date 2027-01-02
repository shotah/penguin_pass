# Harbour Crit

> **Status:** Implemented (`courses/harbour_crit/generate.rs`, `godot/routes/harbour_crit/route.json`, `godot/themes/harbour.json`, harbour basin carve in `pp-ground`/`pp-world-mesh`, `harbour_quay` terrain shader in `terrain.gdshader`, and full harbour kit in `godot/assets/manifests/harbour.json` & `trees.json`).

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

Working title **Harbour Crit**. Proposed id `harbour_crit`. This is a
new punchy harbour-town criterium: quay straights, cobble and brick
sectors, one short kicker, and a flat finish. It is not Millbrook
Crossing's alpine Figure-8, not Tuning Loop's calibration oval, and not
Tidewater Headland's beach lollipop.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md),
[world.md](../world.md). Town kit reuse starts from
[`shop_row`](../../godot/kits/shop_row.json),
[`town_square`](../../godot/kits/town_square.json), and
[`town_church`](../../godot/kits/town_church.json). Millbrook
riverside-town meshes are listed in [assets.md](../assets.md).

A later `courses/harbour_crit/generate.rs` can copy the pack fields,
start pose, PLAN, elevation knots, zones, pins, crossing, rivers, and
surfaces from this file. Theme `harbour` and the new kits still land
first. The course geometry itself is fully specified.

## Ride story

The rider starts on the Inner Quay heading east, hard cobbles under
the wheels, harbour water on the right, and a cargo crane already in
the forward cone. The first minute is a flat race launch: lamps,
bunting, and the Inner Quay Sprint, then a left hook onto the East
Mole and a short iron deck over the lock cut.

From the mole the lap climbs a brick warehouse terrace and kicks up
**Harbour Steps**, a short cobbled rise that tops out on the church
terrace. The drop back toward Old Town eases before the tight bends.
Old Town is brick and hard cobble, with the `R 62 m` right-hand bend
on a gentle grade. The west market and Fish Quay return the rider to
the water. The Outer Quay sprint runs home to a flat finish straight.

The ride is a trainer workout first. Grade stays honest. Start and
finish are flat. Descents ease before tight bends. The effort
signature is VO2 and anaerobic repeats with race-pace surges, high
cadence, and short recoveries on the quay.

## Identity

| Field | Plan |
| --- | --- |
| Id | `harbour_crit` |
| Name | Harbour Crit |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `harbour` (new) |
| Mood | `energetic` |
| Bots | `true` |
| Arcade | `true` (default) |
| Training use | VO2 / anaerobic repeats and race-pace surges |

**Mood `energetic`.** Quay sprints, cobble corners, and the Harbour
Steps kicker are race efforts. `cruising` belongs to tempo laps such
as Tidewater Headland. `solitary` belongs to Lonely Road.

**Bots `true`.** Quay straights are long enough to draft, and the race
mood wants a small group on the road. Tuning Loop keeps bots off so
trainer speed checks stay clean; this course is not a calibration
loop.

**Arcade `true`.** Fish and powerups stay at the Settings default.
This is a workout circuit, not a watt-target staircase.

A default indoor session is three to five laps: race-pace lap, VO2
lap with a hard Harbour Steps, anaerobic lap with corner surges, then
a finish-sprint lap.

## Roster distinctness

Each shipped loop is a different road. Harbour Crit changes planform,
elevation signature, and act order together.

| Course | What it is | How Harbour Crit differs |
| --- | --- | --- |
| [Millbrook Crossing](../course.md#millbrook-crossing) | Alpine Figure-8 town and lake, rock tunnel, `71.0 m` ascent | Single-lobe town circuit, no self-crossing, no tunnel, sawtooth rollers plus one short kicker, `59.1 m` ascent |
| [Tuning Loop](../course.md#tuning-loop) | True-flat `2 km` farmland calibration lap | `6.64 km` race circuit with cobble sectors, kickers, and punchy grade |
| [Penguin Pass](../course.md#penguin-pass) | Alpine grand tour, high col | Harbour town, no mountain, no snow col |
| [Lonely Road](../course.md#lonely-road) | Solitary farmland sweepers | Dense corners, crowds, port furniture |
| [Redrock Caldera](../course.md#redrock-caldera) | Desert Figure-8 oasis | No Figure-8, no oasis bowl, port rather than desert town |
| [Welcome to the Jungle](../course.md#welcome-to-the-jungle) | Karst river-valley ring, crest start | Sea-level quay datum, short urban kickers |
| [Tidewater Headland](tidewater-headland.md) | Beach lollipop, theme `coast`, `179.2 m` ascent | Stays inside port streets; no sand, dune cut, or lighthouse balcony |
| [Fjord Shelf](fjord-shelf.md) | Cold cliff shelf with a rock tunnel | Warm working port, no fjord wall, no tunnel |
| [Salt Basin](salt-basin.md) | Wide salt-pan tempo loop | Dense town corners, cobbles, race mood |

Tidewater Headland also leaves a harbour, then takes the strand.
Harbour Crit never leaves the port. Theme stem `harbour` stays
distinct from Tidewater's `coast`.

Structural axes versus the roster:

1. **Planform:** asymmetric harbour criterium with mixed town corners.
   Not a Figure-8, not a lollipop, not a calibration loop.
2. **Elevation:** sawtooth rollers plus one short kicker. Crest
   `36.96 m`. Not a col, not a headland stair, not a true-flat lap.
3. **Act order:** quay sprint, mole and lock cut, Harbour Steps,
   Old Town cobbles, quay finish.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `6 640.005 m` |
| Total ascent | `59.1 m` (equals the descent) |
| Start elevation | `0.00 m` at the Inner Quay line |
| Crest elevation | `36.96 m` at `2 400 m` |
| Church terrace | `22.60 m` at `3 060 m` |
| Grade | `−6.80%` to `+10.40%` |
| Harbour `water_table_y` | `−2.20 m` |
| Start / finish flat | `|grade| <= 0.5%` from `6 360 m` through `180 m` |
| Longest straight | `405.908 m` |
| Wrapped start/finish straight | `330.000 m` (`154.000 + 176.000`) |
| Minority turn share | `32.92%` (`707.0°` left / `347.0°` right) |
| Minimum radius | `62.0 m`, compound `111.6 → 62 → 111.6 m` |
| Minimum plan clearance | `142.7 m` |
| Footprint | `2 086.6 m` east-west by `1 572.5 m` north-south |
| 200 W lap (default rider, with surfaces) | `13.23 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Proposed order `20` does not collide. Copy these root fields
onto `route.json`.

| Field | Value |
| --- | --- |
| `name` | `Harbour Crit` |
| `description` | `A 6.6 km harbour-town criterium: quay sprints, cobble sectors, the Harbour Steps kicker, and a flat finish on the Inner Quay.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `harbour` |
| `mood` | `energetic` |
| `bots` | `true` |
| `arcade` | `true` |
| `horizon_bearing_rad` | `0.472` |
| `water_table_y` | `-2.20` |
| `catalog.builtin` | `true` |
| `catalog.order` | `20` |
| `records_key` | `route:harbour_crit` |
| `badge_id` | `harbour_crit` |
| `layout_seed` | `20` |

`horizon_bearing_rad` points from the start toward the East Mole crane
(`atan2(z, x)` of the crane road sample at `980 m`, from `+X` toward
`+Z`).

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

The rider launches east along the Inner Quay. Harbour water sits on
the right (south). Town sits inland to the north.

## Planform

**Asymmetric harbour criterium.** A closed single-lobe town circuit.
The road never crosses itself. Harbour water stays outside the south
quay.

Travel order:

1. Inner Quay launch heading east. Harbour on the right.
2. Left hook onto the East Mole. Lock-cut deck on the mole straight.
3. Warehouse terrace and Harbour Steps to the church crest.
4. Eased drop into Old Town. `R 62 m` right-hand bend.
5. West market and Fish Quay.
6. Outer Quay return and flat finish.

Left turns dominate the town circuit. Right-hand warehouse, inland,
and Old Town kinks supply the minority share `32.92%`. No single-sign
oval. No parallel switchback comb. Every `R < 120 m` bend is a
compound curve: same-sign easements with `R_ease >= 1.8 × R` sit
immediately beside the tight arc. The tightest bend remains the Old
Town `R 62 m` right-hander, flanked by `111.6 m` easements.

```text
                         N
              church terrace / Harbour Steps crest
                    ________/‾‾‾‾\________
                   /  Old Town     inland   \
          west    |   cobbles      terrace   |  warehouse
          market  |                          |  bulge
                  |                          |
          Fish    |     PORT STREETS         |  East Mole
          Quay     \                        /
                    \______ Inner Quay ____/     start/finish → east
          ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
                     HARBOUR BASIN
                         S
```

Harbour at the origin, Inner Quay along `z ≈ 0`, church terrace near
`z = +1 334 m`, west market near `x = −1 134 m`.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 176.000 | — | — | 0.000 |
| 2 | arc | 169.2 | +2.6 | +0.044664586 | 176.000 |
| 3 | arc | 94.0 | +4.0 | +0.070187206 | 183.557 |
| 4 | arc | 169.2 | +2.6 | +0.044664586 | 190.155 |
| 5 | line | 206.662 | — | — | 197.712 |
| 6 | arc | 138.0 | +18.9 | +0.329418581 | 404.374 |
| 7 | line | 262.493 | — | — | 449.834 |
| 8 | arc | 154.8 | +12.0 | +0.209439510 | 712.327 |
| 9 | arc | 86.0 | +18.5 | +0.322931009 | 744.748 |
| 10 | arc | 154.8 | +12.0 | +0.209439510 | 772.520 |
| 11 | line | 289.305 | — | — | 804.941 |
| 12 | arc | 133.2 | +14.7 | +0.256301192 | 1094.246 |
| 13 | arc | 74.0 | +29.4 | +0.512602383 | 1128.386 |
| 14 | arc | 133.2 | +14.7 | +0.256301192 | 1166.318 |
| 15 | line | 235.928 | — | — | 1200.458 |
| 16 | arc | 122.4 | −19.0 | −0.331230802 | 1436.386 |
| 17 | arc | 68.0 | −38.0 | −0.662461605 | 1476.928 |
| 18 | arc | 122.4 | −19.0 | −0.331230802 | 1521.976 |
| 19 | line | 161.160 | — | — | 1562.518 |
| 20 | arc | 162.0 | +20.0 | +0.349065850 | 1723.678 |
| 21 | arc | 90.0 | +47.7 | +0.832912851 | 1780.227 |
| 22 | arc | 162.0 | +20.0 | +0.349065850 | 1855.189 |
| 23 | line | 239.604 | — | — | 1911.738 |
| 24 | arc | 147.6 | +17.4 | +0.303006414 | 2151.342 |
| 25 | arc | 82.0 | +34.7 | +0.606012828 | 2196.066 |
| 26 | arc | 147.6 | +17.4 | +0.303006414 | 2245.759 |
| 27 | line | 326.807 | — | — | 2290.482 |
| 28 | arc | 115.2 | −20.0 | −0.349065850 | 2617.289 |
| 29 | arc | 64.0 | −42.9 | −0.748309631 | 2657.502 |
| 30 | arc | 115.2 | −20.0 | −0.349065850 | 2705.394 |
| 31 | line | 293.856 | — | — | 2745.606 |
| 32 | arc | 198.0 | +12.0 | +0.209439510 | 3039.462 |
| 33 | arc | 110.0 | +47.4 | +0.827878427 | 3080.931 |
| 34 | arc | 198.0 | +12.0 | +0.209439510 | 3171.998 |
| 35 | line | 214.339 | — | — | 3213.467 |
| 36 | arc | 136.8 | +20.0 | +0.349065850 | 3427.806 |
| 37 | arc | 76.0 | +62.9 | +1.098658229 | 3475.558 |
| 38 | arc | 136.8 | +20.0 | +0.349065850 | 3559.056 |
| 39 | line | 85.986 | — | — | 3606.808 |
| 40 | arc | 111.6 | −20.0 | −0.349065850 | 3692.794 |
| 41 | arc | 62.0 | −90.6 | −1.581290898 | 3731.750 |
| 42 | arc | 111.6 | −20.0 | −0.349065850 | 3829.790 |
| 43 | line | 278.188 | — | — | 3868.746 |
| 44 | arc | 158.4 | +15.0 | +0.262547056 | 4146.934 |
| 45 | arc | 88.0 | +30.1 | +0.525094113 | 4188.521 |
| 46 | arc | 158.4 | +15.0 | +0.262547056 | 4234.729 |
| 47 | line | 398.532 | — | — | 4276.317 |
| 48 | arc | 144.0 | +16.6 | +0.289375344 | 4674.849 |
| 49 | arc | 80.0 | +33.2 | +0.578750688 | 4716.519 |
| 50 | arc | 144.0 | +16.6 | +0.289375344 | 4762.819 |
| 51 | line | 303.924 | — | — | 4804.489 |
| 52 | arc | 129.6 | −12.0 | −0.209439510 | 5108.413 |
| 53 | arc | 72.0 | −23.0 | −0.400574108 | 5135.556 |
| 54 | arc | 129.6 | −12.0 | −0.209439510 | 5164.397 |
| 55 | line | 170.882 | — | — | 5191.541 |
| 56 | arc | 176.4 | +20.0 | +0.349065850 | 5362.423 |
| 57 | arc | 98.0 | +56.0 | +0.976712595 | 5423.998 |
| 58 | arc | 176.4 | +20.0 | +0.349065850 | 5519.716 |
| 59 | line | 228.826 | — | — | 5581.291 |
| 60 | arc | 162.0 | +6.7 | +0.116148760 | 5810.117 |
| 61 | arc | 90.0 | +10.5 | +0.182519480 | 5828.933 |
| 62 | arc | 162.0 | +6.7 | +0.116148760 | 5845.360 |
| 63 | line | 187.183 | — | — | 5864.176 |
| 64 | arc | 194.4 | −2.1 | −0.036232094 | 6051.359 |
| 65 | arc | 108.0 | −3.3 | −0.056936147 | 6058.403 |
| 66 | arc | 194.4 | −2.1 | −0.036232094 | 6064.552 |
| 67 | line | 405.908 | — | — | 6071.595 |
| 68 | arc | 180.0 | −1.0 | −0.017453293 | 6477.503 |
| 69 | arc | 100.0 | −1.3 | −0.022185741 | 6480.645 |
| 70 | arc | 180.0 | −1.0 | −0.017453293 | 6482.863 |
| 71 | line | 154.000 | — | — | 6486.005 |
PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / Inner Quay | `0` | `(0.00, 0.00)`, heading `0°` |
| Lock-cut deck | `900–932` | mid `(772.08, 345.10)`, heading `70.5°` |
| East Mole crane | `980` | `(793.41, 405.40)`, heading `70.5°` |
| Harbour Steps crest | `2 400` | `(328.44, 1 308.97)`, heading `210.5°` |
| Old Town `R 62 m` | `3 731.8–3 829.8` | apex near `(−497.4, 1 177.8)` |
| Outer Quay | `5 680` | `(−951.87, −30.04)`, heading `346.9°` |
| Finish flat | `6 360–6 640.005` | heading `0°` into the line |

### Turtle-walk proof

A 1 m turtle from `(0, 0)` heading `0` along the PLAN above:

| Check | Result |
| --- | --- |
| End position | `(0.000072, −0.000147)` |
| Close gap | `0.000164 m` |
| End heading | `0.000000°` |
| Horizontal length | `6 640.005 m` |
| Left / right | `707.025°` / `347.025°` |
| Minority share | `32.92%` |
| Longest straight | `405.908 m` |
| Wrapped start/finish | `330.000 m` |
| Straight CV | `0.310` |
| Minimum radius | `62.0 m` |
| Plan clearance (`> 200 m` along-track) | `142.7 m` at `3 680.8` / `3 881.7` |
| Footprint | `2 086.6 m` east-west by `1 572.5 m` north-south |
| Bounding box | `x −1 247.6 … 839.0`, `z −63.2 … 1 509.3` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor. Straight CV clears the `0.25` design
target. Every `R < 120 m` tight arc is flanked by same-sign easements.

### Path atlas

Stations sit every `250–500 m`, plus the lock cut, Harbour Steps crest,
Old Town `R 62 m` bend, Fish Quay, and finish. Headings come from a
turtle-walk of the written PLAN; those PLAN numbers stay as authored.
Grade is the elevation-knot span at the station. Surface and enclosure
follow the authored spans. Forward-cone sightlines use the `±25°`
cone: crane, warehouse, church, old town, market.

| Distance (m) | Heading | Grade | Surface | Enclosure | Forward-cone sightline |
| --- | --- | --- | --- | --- | --- |
| `0` | `0°` | `+0.00%` | `cobblestones-hard` | `village-lane` | Inner Quay east; crane ahead-left just outside the `±25°` cone |
| `400` | `9.1°` | `+0.25%` | `cobblestones-hard` | `village-lane` | Inner Quay Sprint; harbour right; crane still left of the cone |
| `650` | `28.0°` | `+0.55%` | `concrete-plates` | `open-right` | Mole approach; harbour opening right; crane growing left of the cone |
| `916` | `70.5°` | `+0.30%` | `smooth` | `open-right` | Lock-cut deck; crane on the mole; warehouse terrace ahead |
| `1 280` | `129.3°` | `+1.40%` | `brick-road` | `village-lane` | Warehouse at the roadside; church on the terrace; Old Town distant |
| `1 680` | `53.3°` | `−0.90%` | `brick-road` | `village-lane` | Second warehouse row; Harbour Steps still around the inland bend |
| `1 980` | `141.1°` | `+5.60%` | `cobblestones-soft` | `open-right` | Harbour Steps cobble rise; church just off the left cone on the crest |
| `2 400` | `210.5°` | `−3.20%` | `smooth` | `open-right` | Crest: church at the left roadside; market distant on the west quay |
| `2 780` | `127.6°` | `+1.40%` | `brick-road` | `village-lane` | Church terrace ahead; Old Town square in the cone |
| `3 180` | `189.4°` | `−1.80%` | `brick-road` | `village-lane` | Old Town square ahead; cobble streets closing in |
| `3 480` | `222.4°` | `+4.20%` | `cobblestones-hard` | `village-lane` | Old Town cobbles; market distant beyond the west bends |
| `3 780.8` | `236.7°` | `+0.45%` | `brick-road` | `village-lane` | `R 62 m` right-hander; market ahead toward the west quay |
| `4 180` | `183.4°` | `−1.50%` | `brick-road` | `village-lane` | Brick sector; market still around the west hook |
| `4 560` | `231.6°` | `+1.80%` | `cobblestones-soft` | `village-lane` | West market street; fish hall still off the right cone |
| `4 960` | `297.9°` | `−2.40%` | `concrete-plates` | `village-lane` | Fish hall ahead; Fish Quay opening toward the harbour |
| `5 420` | `269.7°` | `−1.90%` | `concrete-plates` | `open-right` | Fish Quay dock; harbour right; Outer Quay still turning |
| `5 820` | `350.4°` | `−1.90%` | `cobblestones-hard` | `open-right` | Outer Quay; crane just off the left cone across the basin |
| `6 220` | `3.3°` | `−0.85%` | `cobblestones-hard` | `open-right` | Finish approach; crane distant across the harbour; Inner Quay ahead |
| `6 640.005` | `0°` | `+0.00%` | `cobblestones-hard` | `village-lane` | Finish line: same Inner Quay cone as the launch; crane ahead-left |

From the saddle the lap reads as a harbour criterium. The Inner Quay
is a flat cobble launch, harbour on the right, lamps and shops inland,
with the East Mole crane ahead-left of the start line. The mole then
opens the water on the right, crosses the lock-cut deck, and holds the
crane and warehouse terrace in the cone. Harbour Steps kick up a
cobbled rise to the church crest, then the drop eases before the town
bends. Old Town compresses into brick and hard cobble, with the
`R 62 m` right-hander on a gentle grade and the market drawing the eye
west. Fish Quay returns the rider to the water, and the Outer Quay
sprint runs the harbour wall home to the flat Inner Quay finish.

### Corner easements

Every tight arc with `R < 120 m` is immediately flanked by same-sign
easement arcs. `R_ease >= 1.8 × R` and `R_ease <= 400 m`. No straight
sits between an easement and its tight arc. Easement arcs themselves
are the wider members of those compounds.

| Tight R (m) | Sweep | Ease R (m) | `1.8 × R` | Compound |
| --- | --- | --- | --- | --- |
| 94.0 | +4.0° | 169.2 | 169.2 | `169.2 → 94 → 169.2` |
| 86.0 | +18.5° | 154.8 | 154.8 | `154.8 → 86 → 154.8` |
| 74.0 | +29.4° | 133.2 | 133.2 | `133.2 → 74 → 133.2` |
| 68.0 | −38.0° | 122.4 | 122.4 | `122.4 → 68 → 122.4` |
| 90.0 | +47.7° | 162.0 | 162.0 | `162.0 → 90 → 162.0` |
| 82.0 | +34.7° | 147.6 | 147.6 | `147.6 → 82 → 147.6` |
| 64.0 | −42.9° | 115.2 | 115.2 | `115.2 → 64 → 115.2` |
| 110.0 | +47.4° | 198.0 | 198.0 | `198.0 → 110 → 198.0` |
| 76.0 | +62.9° | 136.8 | 136.8 | `136.8 → 76 → 136.8` |
| 62.0 | −90.6° | 111.6 | 111.6 | `111.6 → 62 → 111.6` |
| 88.0 | +30.1° | 158.4 | 158.4 | `158.4 → 88 → 158.4` |
| 80.0 | +33.2° | 144.0 | 144.0 | `144.0 → 80 → 144.0` |
| 72.0 | −23.0° | 129.6 | 129.6 | `129.6 → 72 → 129.6` |
| 98.0 | +56.0° | 176.4 | 176.4 | `176.4 → 98 → 176.4` |
| 90.0 | +10.5° | 162.0 | 162.0 | `162.0 → 90 → 162.0` |
| 108.0 | −3.3° | 194.4 | 194.4 | `194.4 → 108 → 194.4` |
| 100.0 | −1.3° | 180.0 | 180.0 | `180.0 → 100 → 180.0` |

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Launch | `0–1 680 m` | Flat quay, Inner Quay Sprint, East Mole, lock cut | `village-lane` quay, then open mole | `harbour_crane`; lock-cut deck |
| 2. Feature | `1 680–3 200 m` | Warehouse terrace, Harbour Steps, crest, eased drop, church | Cobble compression on the rise; terrace release | `town_church`; `harbour_warehouse` |
| 3. Release | `3 200–5 120 m` | Old Town `R 62 m` bend, cobbles, brick sector, west market | `village-lane` streets, then market opening | `town_square`; `shop_row` |
| 4. Finish | `5 120–6 640.005 m` | Fish Quay, Outer Quay Sprint, flat finish | Harbour opens again; `village-lane` finish | `fish_market`; finish arch |

Act 1 puts the crane in the start sightline. Act 2 holds a crest
breather of `120 m` (`2 400–2 520 m`) before the descent steepens
past `−4%`. The Old Town `R 62 m` bend sits on `−0.40%`.

## Elevation and grade

Closed-loop datum is the Inner Quay line. Crest `36.96 m` at
`2 400 m`. Harbour Steps from `1 980 m` (`11.20 m`) to `2 400 m`
(`36.96 m`) gains `25.8 m`. The `+10.40%` kick is `2 210–2 300 m`.
The `−6.80%` floor runs `2 520–2 660 m`. Finish ease is `−0.85%` on
`6 120–6 360 m`. From `6 360 m` through `180 m` the road is flat at
`0.00 m`.

```text
3D m    grade
    0   .......... Inner Quay launch, hard cobble, flat
  180   .......... Inner Quay Sprint
  560   #......... concrete East Mole
  900   #......... lock-cut deck
 1280   ##........ brick warehouse terrace
 1780   #......... brick dip, cobble approach
 1980   ######.... Harbour Steps, 5.6% → 7.8% → 10.4%
 2300   #......... crest terrace, church sightline
 2520   ######.... eased drop, −6.8% then −4.1% before town bends
 2780   ##........ church terrace
 3360   ####...... Old Town cobbles and short roller
 3730   #......... R 62 m bend, −0.4%
 4180   ###....... brick sector
 4560   ##........ west market
 5120   ###....... return mole and Outer Quay
 5680   ##........ Outer Quay Sprint
 6360   .......... flat finish into the Inner Quay
```

Knots below are the generator elevation table. Grade is the outgoing
span grade at that distance. Where a knot starts a new span, the
table lists that outgoing grade.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 180.0 | 0.00 | +0.25 |
| 560.0 | 0.95 | +0.55 |
| 900.0 | 2.82 | +0.30 |
| 932.0 | 2.92 | +0.80 |
| 980.0 | 3.30 | +1.10 |
| 1 280.0 | 6.60 | +1.40 |
| 1 580.0 | 10.80 | −0.90 |
| 1 780.0 | 9.00 | +1.10 |
| 1 980.0 | 11.20 | +5.60 |
| 2 100.0 | 17.92 | +7.80 |
| 2 210.0 | 26.50 | +10.40 |
| 2 300.0 | 35.86 | +1.10 |
| 2 400.0 | 36.96 | −3.20 |
| 2 520.0 | 33.12 | −6.80 |
| 2 660.0 | 23.60 | −4.10 |
| 2 780.0 | 18.68 | +1.40 |
| 3 060.0 | 22.60 | −1.80 |
| 3 360.0 | 17.20 | +4.20 |
| 3 560.0 | 25.60 | −0.40 |
| 3 760.0 | 24.80 | +0.45 |
| 4 180.0 | 26.69 | −1.50 |
| 4 560.0 | 20.99 | +1.80 |
| 4 900.0 | 27.11 | −2.40 |
| 5 280.0 | 17.99 | −1.90 |
| 5 680.0 | 10.39 | −1.90 |
| 6 120.0 | 2.03 | −0.85 |
| 6 360.0 | 0.00 | +0.00 |
| 6 490.0 | 0.00 | +0.00 |
| 6 640.005 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `59.1 m` | pass |
| Crest `36.96 m` | pass |
| Grade `−6.80%` to `+10.40%` | pass |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`6 360–180 m`, `460 m`) |
| Finish knots `6 360`, `6 490`, and `6 640.005` | pass (`0.00 m`, `0.00%`) |
| Lock-cut deck `|grade| <= 3.5%` | pass (`+0.30%` on `900–932 m`) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`2 400–2 520 m`) |
| Old Town `R 62 m` grade | pass (`−0.40%`) |
| Descent never enters `R < 55 m` steeper than `−7%` | pass (min `R 62 m`) |

The generator smooths joins. Do not store `grade` beside the baked
`centerline`.

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below use the elevation knots and the authored surface `Crr`
multipliers. They are planning estimates, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Launch | `0–1 680 m` | `3.46 min` | `240–280 W` race pace; `300–340 W` through Inner Quay Sprint |
| 2. Feature | `1 680–3 200 m` | `3.97 min` | `210–240 W` approach; `360–420 W` on Harbour Steps (`~2 min` VO2); `180–210 W` on the crest and eased drop |
| 3. Release | `3 200–5 120 m` | `3.74 min` | `250–290 W` town tempo; `400–500 W` anaerobic `20–40 s` out of cobble corners; `200–220 W` recoveries |
| 4. Finish | `5 120–6 640 m` | `2.07 min` | `250–280 W` on the return quay; `420–550 W` Outer Quay and finish sprint |
| **Lap** | **`6 640 m`** | **`13.23 min`** | **VO2 / anaerobic with race-pace surges** |

200 W speeds on this profile sit near `33.0 km/h` on hard cobble,
`32.7 km/h` on the lock-cut deck, `7.9 km/h` on the `+10.4%` kick,
and `65 km/h` on the `−6.8%` drop.

## Named segments

| Id | Name | Kind | Span | Category | 200 W time |
| --- | --- | --- | --- | --- | --- |
| `inner_quay_sprint` | Inner Quay Sprint | sprint | `30–330 m` | — | `33 s` |
| `harbour_steps` | Harbour Steps | climb | `1 980–2 400 m` | Cat 4 | `125 s` |
| `old_town_cobbles` | Old Town Cobbles | sprint | `3 600–4 000 m` | — | `44 s` |
| `outer_quay_sprint` | Outer Quay Sprint | sprint | `5 680–6 120 m` | — | `37 s` |

Harbour Steps is the short kicker. Old Town Cobbles covers the
`R 62 m` bend. The two quay sprints bookend the lap.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
`quay-wall` stays on the harbour-facing quay. `town-lamps` stay on
`village-lane` streets. `cut_side` is the inland / uphill side;
harbour water stays on the open side.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `inner_quay_launch` | 0.0 | 404.4 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |
| `inner_quay_open` | 404.4 | 450.0 | `open-right` | `left` | 0.55 | `high` | `none` |
| `inner_quay_wall` | 450.0 | 700.0 | `open-right` | `left` | 0.55 | `high` | `quay-wall` |
| `mole_approach` | 700.0 | 804.9 | `open-right` | `left` | 0.55 | `low` | `none` |
| `east_mole` | 804.9 | 1 200.5 | `open-right` | `left` | 0.60 | `low` | `none` |
| `warehouse_terrace` | 1 200.5 | 1 980.0 | `village-lane` | `none` | 0.55 | `normal` | `none` |
| `harbour_steps` | 1 980.0 | 2 400.0 | `open-right` | `left` | 0.45 | `low` | `none` |
| `crest_terrace` | 2 400.0 | 2 780.0 | `open-right` | `left` | 0.40 | `normal` | `none` |
| `church_terrace` | 2 780.0 | 3 213.5 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |
| `old_town` | 3 213.5 | 4 146.9 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |
| `brick_sector` | 4 146.9 | 4 674.8 | `village-lane` | `none` | 0.55 | `normal` | `none` |
| `west_market` | 4 674.8 | 5 191.5 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |
| `fish_quay_open` | 5 191.5 | 5 360.0 | `open-right` | `left` | 0.55 | `normal` | `none` |
| `fish_quay_wall` | 5 360.0 | 5 600.0 | `open-right` | `left` | 0.55 | `normal` | `quay-wall` |
| `fish_quay_exit` | 5 600.0 | 5 820.0 | `open-right` | `left` | 0.55 | `high` | `none` |
| `outer_quay_wall` | 5 820.0 | 6 060.0 | `open-right` | `left` | 0.55 | `high` | `quay-wall` |
| `outer_quay_open` | 6 060.0 | 6 360.0 | `open-right` | `left` | 0.55 | `high` | `none` |
| `finish_corridor` | 6 360.0 | 6 640.005 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |

`quay-wall` stays brief and single-sided: Inner Quay `450.0–700.0 m`
(`250.0 m`), Fish Quay `5 360.0–5 600.0 m` (`240.0 m`), and Outer
Quay `5 820.0–6 060.0 m` (`240.0 m`). No continuous roadside walls.
Churchyard stone stays inside the `town_church` kit.

## Landmarks

Pins use existing kit ids and the planned harbour kit ids.
`./x course-check --strict` needs those kits on disk before a
flagship pass; the generator can still copy the table now. One hero
per act sits in the forward cone. Streetfront kits use
`parallel_to_road: false`.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `harbour_crane` | 40.0 | `vista` | 0.0 | 16.0 | false | Act 1 weenie on the East Mole |
| `bunting` | 90.0 | `span` | 0.0 | 8.0 | false | Launch colour over the sprint |
| `shop_row` | 220.0 | `left` | 12.0 | 22.0 | false | Inner Quay shops, inland |
| `harbour_beacon` | 760.0 | `right` | 18.0 | 10.0 | false | Mole-head light, harbour side |
| `harbour_crane` | 980.0 | `left` | 22.0 | 18.0 | false | Act 1 mole hero, inland |
| `bridge` | 916.0 | `span` | 0.0 | 10.0 | false | Lock-cut deck; crossing also authored below |
| `harbour_warehouse` | 1 360.0 | `left` | 20.0 | 18.0 | false | Warehouse terrace hero |
| `harbour_warehouse` | 1 720.0 | `left` | 18.0 | 16.0 | false | Second warehouse row |
| `town_church` | 2 400.0 | `left` | 24.0 | 20.0 | false | Act 2 crest hero |
| `sign` | 2 420.0 | `right` | 12.0 | 4.0 | false | Crest milestone |
| `town_church` | 3 040.0 | `left` | 22.0 | 18.0 | false | Church terrace pin |
| `town_square` | 3 280.0 | `left` | 16.0 | 22.0 | false | Act 3 square hero |
| `shop_row` | 3 520.0 | `left` | 12.0 | 22.0 | false | Old Town shops |
| `shop_row` | 3 980.0 | `right` | 12.0 | 20.0 | false | Old Town shops after the `R 62 m` bend |
| `bunting` | 3 640.0 | `span` | 0.0 | 8.0 | false | Old Town colour |
| `fish_market` | 5 040.0 | `right` | 18.0 | 20.0 | false | West market / Fish Quay hero |
| `river_dock` | 5 420.0 | `right` | 16.0 | 14.0 | false | Harbour dock, water side |
| `shop_row` | 5 760.0 | `left` | 12.0 | 20.0 | false | Outer Quay shops, inland |
| `bunting` | 6 400.0 | `span` | 0.0 | 8.0 | false | Finish colour |
| `sign` | 6 520.0 | `left` | 12.0 | 4.0 | false | Finish milestone |

`town_church` at `2 400 m` sits on the crest and satisfies
climb-crest payoff together with the `120 m` breather.

Reuse pins: `shop_row`, `town_square`, `town_church`, `river_dock`,
`bunting`, `bridge`, `sign`. New kit pins: `harbour_crane`,
`harbour_warehouse`, `harbour_beacon`, `fish_market`.

## Crossings

One lock-cut deck. The span sits on the East Mole straight
(`step 11`, `289.305 m` line, `804.941–1 094.246 m`), grade `+0.30%`.

| Field | Value |
| --- | --- |
| `start_m` | `900.0` |
| `length_m` | `32.0` |
| `drop_m` | `3.4` |
| `style` | `iron-truss` |
| `surface` | `smooth` |

Margins to the neighbouring arcs are `95 m` before and `162 m`
after. No second bridge. No grade-separated Figure-8 crossing. No
gallery.

## Rivers

Both channels run downhill only. `harbour_cut` crosses the mole deck
and joins the basin. `harbour_mouth` leaves the basin and runs to
the world edge. Do **not** author a canal parallel to the quay.

### `harbour_cut`

`width_m`: `8.0`. `depth_m`: `1.8`. Source inland of the East Mole,
crosses under the deck at `(772.08, 345.10)`, then falls to
`water_table_y`.

| x | z | water_y |
| --- | --- | --- |
| 583.5 | 411.8 | 1.40 |
| 640.1 | 391.8 | 0.90 |
| 696.7 | 371.8 | 0.20 |
| 734.4 | 358.4 | −0.20 |
| 772.1 | 345.1 | −0.53 |
| 809.8 | 331.8 | −1.10 |
| 847.5 | 318.4 | −1.55 |
| 960.6 | 278.4 | −1.90 |
| 940.0 | 180.0 | −2.10 |
| 920.0 | 40.0 | −2.20 |
| 880.0 | −80.0 | −2.20 |

Join at `water_table_y` is a valid end. `water_y` never increases.
The channel crosses the road; it does not run beside the Inner Quay.

### `harbour_mouth`

`width_m`: `14.0`. `depth_m`: `2.4`. Leaves the basin south of the
Inner Quay and runs south to the world edge, away from the road.

| x | z | water_y |
| --- | --- | --- |
| 400.0 | −80.0 | −2.20 |
| 390.0 | −220.0 | −2.35 |
| 372.0 | −400.0 | −2.55 |
| 350.0 | −640.0 | −2.80 |
| 328.0 | −920.0 | −3.05 |

The mouth stays south of the quay. It does not follow the finish
straight.

## Surfaces

Road surfaces use the existing `RoadSurface` labels. `Crr` follows
[course.md](../course.md). Gravel and packed dirt stay off this lap.

| Start (m) | Length (m) | Surface | Where |
| --- | --- | --- | --- |
| 0.0 | 560.0 | `cobblestones-hard` | Inner Quay launch and sprint |
| 560.0 | 340.0 | `concrete-plates` | East Mole to the lock cut |
| 900.0 | 32.0 | `smooth` | Lock-cut deck |
| 932.0 | 348.0 | `concrete-plates` | Mole after the deck |
| 1 280.0 | 500.0 | `brick-road` | Warehouse terrace |
| 1 780.0 | 620.0 | `cobblestones-soft` | Approach and Harbour Steps |
| 2 400.0 | 380.0 | `smooth` | Crest and eased drop |
| 2 780.0 | 580.0 | `brick-road` | Church terrace into Old Town |
| 3 360.0 | 400.0 | `cobblestones-hard` | Old Town Cobbles |
| 3 760.0 | 800.0 | `brick-road` | Brick sector |
| 4 560.0 | 340.0 | `cobblestones-soft` | West market |
| 4 900.0 | 780.0 | `concrete-plates` | Return mole and Outer Quay |
| 5 680.0 | 960.005 | `cobblestones-hard` | Outer Quay Sprint and finish |

Surface spans cover `0–6 640.005 m` with no gaps.

## Cliffs, galleries, branch roads

**Galleries:** none. This course has no tunnel and no avalanche shed.

**Cliffs:** none. The mole is a quay shelf, not a designed cliff face.

**Branch roads:** one optional warehouse slip, not required for
closure.

| Field | Value |
| --- | --- |
| `id` | `warehouse_slip` |
| `start` pose | `(748.0, 268.0)`, heading `2.802` (inland of the mole) |
| `length_m` | `36.0` |
| `width_m` | `3.6` |
| Note | Inland yard spur; keep the ribbon outside the `2.25 m` carriageway |

## Kit composition

Each NEW kit lists planned mesh ids and layout.

| Kit id | Layout | Mesh ids |
| --- | --- | --- |
| `harbour_warehouse` | `straight` | `pp_harbour_warehouse`, `pp_cargo_bollard`, `pp_street_lamp` |
| `harbour_crane` | `roadside` | `pp_harbour_crane`, `pp_cargo_bollard` |
| `fish_market` | `straight` | `pp_fish_market`, `pp_market_stall`, `pp_cargo_bollard` |
| `harbour_beacon` | `bend` | `pp_harbour_beacon`, `pp_cargo_bollard` |

Reuse kits: `shop_row`, `town_square`, `town_church`, `river_dock`,
`bunting`, `bridge`, `sign`.

## Water

The harbour is one flat basin: `water_table_y: -2.20`. The Inner Quay
at `0.00 m` sits `2.20 m` above that plane. Quay shoulders, warehouse
yards, and town terraces stay above `water_table_y + 0.45 m` except
in the lock-cut channel and the harbour mouth.

**Engine gap (planning):** shipped `water_table_y` floods a valley
basin (Millbrook lake, Redrock oasis). A harbour basin needs the
plane on the seaward side of the quay without drowning inland yards.
That world slice lands before generator work. Until then, keep inland
relief above the table except in the two authored channels.

Terrestrial scatter and town buildings stay above
`water_table_y + 0.45 m`. Boats, quay walls, and bollards may sit at
the waterline.

Do not run a long narrow channel parallel to the quay inside the
basin. See [course-lessons.md](../course-lessons.md) sections 1, 22,
and 23.

## Models and kits

Reuse only what still reads as a working port. Do not pin alpine
`hut`, desert `cactus`, `oasis_palms`, jungle stilt kits, or Lonely
Road abandoned farmsteads. Willows and alpine meadow scatter do not
belong on this quay.

**Reuse candidates** (existing kits / meshes):

| Id | Use |
| --- | --- |
| `shop_row` | Inner Quay, Old Town, Outer Quay shops |
| `town_square` | Old Town square |
| `town_church` | Crest and church terrace |
| `river_dock` | Fish Quay dock; keep a harbour shade tree, not a willow identity |
| `bunting` | Launch, Old Town, finish colour |
| `bridge` | Lock-cut deck (`pp_bridge_truss`) |
| `sign` | Crest and finish milestones |
| `pp_quay_wall` | Brief harbour furniture |
| `pp_street_lamp` | Town lamps |
| `pp_dock_boat` | Harbour waterline |
| start / finish arch | Existing gantry |

**NEW harbour meshes** (one model, one later mesh-author pass each):

| Mesh id | Role |
| --- | --- |
| `pp_harbour_warehouse` | Working quay shed, brick and timber |
| `pp_harbour_crane` | Cargo crane weenie on the mole |
| `pp_fish_market` | Covered market hall on the west quay |
| `pp_harbour_beacon` | Working harbour light on the mole head |
| `pp_cargo_bollard` | Quay furniture beside `pp_quay_wall` |

**NEW kits:** `harbour_warehouse`, `harbour_crane`, `fish_market`,
`harbour_beacon`. Landmark pins in this file already use those ids.

## New theme, ground, horizon, audio, climate

There is no harbour theme today. Shipped stems are `alpine`,
`desert`, `farmland`, and `jungle`. Harbour Crit needs
`godot/themes/harbour.json`. Reuse of `alpine` would hang Mount
Penguin, snow bands, and Millbrook's valley lake on a working port.

| Theme field | Planning target |
| --- | --- |
| Stem | `harbour` |
| `ground_style` | `harbour_quay` (new; not alpine meadow, not beach sand) |
| `climate` | `temperate`; `snow_becomes_dust: false`; no alpine snow band |
| `horizon.kind` | low downs / mole head; not `amphitheatre` with `pp_mount_penguin` |
| `horizon.hero_id` | empty, or a distant mole; the crane is a course landmark |
| `lint.max_straight_m` | `700` |
| Water `deep_color` / `bank_color` | grey-green basin, darker than Millbrook's alpine lake |
| Dock / shore | harbour shade tree and `pp_reeds` at the dock only |
| Scatter altitude | roadside bands must cover ride elevations `0–37 m` |
| Audio | harbour water, gulls, distant yard noise; not alpine birds, not a beach loop |
| Crowds | temperate wardrobe |

Until that theme exists, a generator must not ship on `alpine` as a
stand-in.

## Design-rule checklist

Planning targets against [course-design.md](../course-design.md). The
generator still has to prove them with `./x course-check --strict`.

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `13.23 min` lap; Harbour Steps `125 s`; beats `45–90 s` |
| Terrain-coherent routing | Quay, mole, warehouse terrace, Old Town, Fish Quay, quay return |
| Compression → release | Quay lane, cobble kicker, church terrace, Old Town, quay return |
| Weenies and earned height | Crane in the start cone; church on the crest |
| Distinct roster identity | Harbour criterium + sawtooth kicker + quay-first acts |
| Mixed turns | `32.92%` minority share |
| Straight diversity | Longest `405.908 m`; `CV 0.310` |
| No switchback comb | Town corners, not hairpin ladders |
| Corner easements | Every `R < 120 m` tight arc has same-sign `1.8 × R` easements |
| Safe descents | Floor `−6.80%`; min `R 62 m`; `R 62 m` bend at `−0.40%` |
| Varied climb signature | Progressive Harbour Steps kicker, not one constant ramp |
| Crossing deck | Lock cut on a straight, grade `+0.30%` |
| Start / finish flat | `|grade| <= 0.5%` from `6 360 m` through `180 m` |
| Crest payoff | `120 m` breather at `2 400–2 520 m` |
| Plan clearance | `142.7 m` |
| Open outsides | Harbour kept open on the quay side |
| Furniture restraint | Default `none`; `quay-wall` spans `<= 250 m` |
| Water downhill | Basin table plus lock cut and mouth that only fall |
| Finish-grade consistency | `6 360`, `6 490`, and `6 640.005` are `0.00 m` at `0.00%` |
| Review gate | Geometry is specified; theme, kits, and harbour-table slice still land before a strict pass |

## Implementation order (later)

This file does not start that work. When a later session implements
the course, the order is:

1. World slice for a harbour basin table that does not drown inland
   yards.
2. Theme `harbour`, ground, palette lock, audio stems.
3. New meshes and kits.
4. Generator under `courses/harbour_crit/`, then
   `godot/routes/harbour_crit/route.json`.
5. `./x course-check --strict`, review sheets, `./x course-shots`,
   and a [course.md](../course.md) row.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[course.md](../course.md), [art-direction.md](../art-direction.md), or
any other doc. It does not register `harbour_crit` in the picker.

Also out of scope: a Figure-8, rock tunnel, or grade-separated
overpass; a flat calibration lap; a mountain climb; beach, dune, or
headland scenery; gravel or farm furniture; changing any shipped
route.
