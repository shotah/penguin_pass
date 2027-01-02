# Vineyard Terraces

> **Status:** Implemented and polished (`courses/vineyard_terraces/generate.rs`,
> `godot/routes/vineyard_terraces/route.json`, `godot/themes/vineyard.json`,
> `godot/assets/manifests/vineyard.json`, `trees.json`, `undergrowth.json`,
> `godot/kits/vineyard_*.json`, `godot/kits/cypress_allee.json`, and the
> `vineyard_rows` terrain shader mode in `godot/shaders/terrain.gdshader`).
> Passes `./x course-check --strict` (both geometry and road occupancy) with
> 0 errors and 0 warnings.

> **Directions in this plan are mirrored.** It was written from a map with
> +Z up. In the 3D world a positive arc turns the rider **right**, so turn
> directions, clockwise and counter-clockwise, and which side the inside of
> the loop falls on are reversed here. `left` and `right` values in
> `route.json` fields such as `side` and `enclosure` are the rider's real
> sides. Check the shipped route before relying on a side named in this
> plan. See [coordinates.md](../coordinates.md).

Working title **Vineyard Terraces**. Proposed id `vineyard_terraces`.
This is a new hillside wine-country loop: terraced slopes, a village
launch, a staircase climb with balcony breathers, a ridge traverse over
vine rows, and a descent through a chapel bend to a mill race. Lonely
Road already owns the solitary inland farmland highway. Millbrook
Crossing already owns the alpine town Figure-8. Tuning Loop already
owns the true-flat farmland calibration circuit. This ride climbs.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md) farmland palette as
the prairie baseline, [world.md](../world.md). Theme and kits read for
this plan: [`godot/themes/farmland.json`](../../godot/themes/farmland.json),
[`farmstead`](../../godot/kits/farmstead.json),
[`barn`](../../godot/kits/barn.json),
[`windmill`](../../godot/kits/windmill.json),
[`hay_barn`](../../godot/kits/hay_barn.json),
[`pasture`](../../godot/kits/pasture.json),
[`mill`](../../godot/kits/mill.json),
[`silo_row`](../../godot/kits/silo_row.json). Other planning rides:
[Tidewater Headland](tidewater-headland.md),
[Fjord Shelf](fjord-shelf.md), [Salt Basin](salt-basin.md).

A later `courses/vineyard_terraces/generate.rs` can copy the pack
fields, start pose, PLAN, elevation knots, zones, pins, crossing, and
`mill_race` from this file. Theme, kits, and meshes still land first.
The course geometry itself is fully specified.

## Ride story

The rider leaves a wine village on a flat launch straight, with the
church tower and a hillside winery already in the forward cone. The
road takes a rising contour through lower vineyards, then the Terrace
Stair climbs the east flank in steep pitches broken by balcony
breathers. From those balconies the rider looks down on the lower
ribbon and the village floor. Two eased hairpins, never a comb, turn
the stair onto the next terrace. The crest is a ridge saddle over vine
rows, with a rolling traverse before the drop. The descent eases into
a chapel bend, then carves the west flank. A mill race crosses under a
short deck on the valley return, the winery sits beside the water, and
the finish arch stands back in the village. The lap is an indoor
climbing-endurance and sweet-spot staircase.

## Identity

| Field | Plan |
| --- | --- |
| Id | `vineyard_terraces` |
| Name | Vineyard Terraces |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `vineyard` (new) |
| Mood | `cruising` |
| Bots | `false` |
| Arcade | `false` |
| Training use | climbing endurance / sweet-spot staircase |

**Mood `cruising`.** The Terrace Stair is a long seated sweet-spot
block with balcony recoveries. `energetic` belongs to the Figure-8
town circuits and the jungle ring. `solitary` belongs to Lonely Road
and would relax the pacing gates.

**Bots `false`.** Sweet-spot and climbing endurance are watt-target
efforts. Draft changes CdA and would spoil the force balance the rider
is holding. Tuning Loop already keeps bots off so trainer checks stay
clean; this course keeps them off so the staircase stays honest.

**Arcade `false`.** Fish and powerups change mass or CdA. A sweet-spot
staircase wants the stored rider profile, not a pickup.

A default indoor session is one lap at the suggested powers, about
`36 min` at a steady `200 W`, or one sweet-spot lap near `182 W` on
the stair. Two laps is a long climbing-endurance day.

## Why the theme stem is `vineyard`

Farmland is the wrong look for this road. Shipping
[`farmland.json`](../../godot/themes/farmland.json) paints open prairie:
`ground_style` `farmland_crops`, wheat scatter, `18 m` relief on an
`1 800 m` wavelength, `terraced: false`, horizon `none`, dead desert
trees and bushes, and a `2 500 m` straight cap. Lonely Road and Tuning
Loop already use that stem. Kit and scatter notes on farmland would
still read as a golden highway with a winery pinned beside it.

The `mill` kit already aliases `winery` and places `pp_winery`. That
mesh can dress a hillside estate. It cannot turn wheat rows, prairie
swells, or a missing horizon into wine country.

| Farmland field | Why it fails on Vineyard Terraces |
| --- | --- |
| `ground_style` `farmland_crops` | Wheat furrows, not vine-row soil |
| Scatter `pp_wheat` | Prairie crop, not trellised vines |
| Scatter dead desert trees / bushes | Lonely Road verge, not cypress |
| `relief.amplitude_m` `18` / `wavelength_m` `1800` | Prairie swells; this lap climbs `308.7 m` |
| `horizon.kind` `none` | Open plains sky; the ridge needs a far hill line |
| `lint.max_straight_m` `2500` | Highway cap; hillside roads hug contours |
| Kits `barn`, `windmill`, `hay_barn`, `pasture`, `silo_row`, `farmstead` | Working prairie farm, not a wine village |

`vineyard` is the planned stem. An unknown stem today falls back to
alpine meadow, a ridge horizon, a `1 500 m` straight cap, and temperate
crowds. The theme file has to land before a strict visual pass. The
PLAN, pins, and river waypoints do not wait on that slice.

## Roster distinctness

Each shipped loop is a different road. Vineyard Terraces changes
planform, elevation signature, and act order together.

| Loop | What it is | How Vineyard Terraces differs |
| --- | --- | --- |
| Penguin Pass | Alpine grand tour from a Swiss resort to snowy Col du Pingouin, then a canyon descent | Wine-village datum, terrace stair, ridge over vines, chapel descent; no snow col |
| Millbrook Crossing | Alpine Figure-8 town and inland lake, grade-separated rock tunnel | Open hillside circuit, no Figure-8, no lake, no tunnel |
| Redrock Caldera | Desert Figure-8 oasis and mesa | Temperate vine slopes; no oasis, no adobe, no mesa volcano |
| Lonely Road | Solitary inland prairie highway, `18 km`, prairie swells, `−2.2%` to `+3.2%`, `125.8 m` ascent | Closed hillside loop, village launch, staircase climb, `308.7 m` ascent, grade to `+9.00%` / `−8.40%` |
| Welcome to the Jungle | Tropical karst ring that starts on the crest and descends first | Starts in the valley village, climbs mid-lap, vine ridge rather than a karst river |
| Tuning Loop | True-flat farmland calibration circuit | Climbing wine-country workout; Tuning Loop stays the speed-and-distance check |
| Tidewater Headland (planning) | Sand, tide, lollipop headland | Inland hillside, no sea table, no harbour |
| Fjord Shelf (planning) | Cold fjord wall, shelf stair, rock tunnel | Warm vine terraces, no fjord, no tunnel |
| Salt Basin (planning) | Desert playa tempo with one late kicker | Early staircase climb, ridge traverse, chapel descent; no salt pan |

Structural axes versus the roster:

1. **Planform:** asymmetric hillside circuit. Village on the valley
   floor, stair up the east flank, ridge along the crest, descent down
   the west flank. Not a Figure-8, not a prairie S-loop, not a
   crest-start ring.
2. **Elevation:** one sustained staircase climb (`+8.2%` to `+9.0%`
   pitches, `+2.1%` to `+2.7%` balconies) to a vine ridge, then a
   chapel descent. Lonely Road stays inside `±3.2%`.
3. **Act order:** village launch, vineyard contour, terrace stair,
   ridge traverse, chapel descent, mill return.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline. Do not store `grade` beside that centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `14 510.738 m` |
| 3D length from planning grades | `14 531.5 m` |
| Total ascent | `308.65 m` (equals the descent) |
| Start elevation | `0.00 m` at the village line |
| High point | `302.08 m` at `7 579 m` |
| Crest / ridge shelf | `299.09 m` at `8 915 m` |
| Mill deck elevation | `86.64 m` at `13 048 m` |
| Finish elevation | `0.00 m` |
| Grade | `−8.40%` to `+9.00%` |
| Start / finish flat | `|grade| <= 0.5%` from `14 330.7 m` through `180 m` |
| Longest straight | `872.739 m` wrapped start/finish (`420.000 + 452.739`) |
| Minority turn share | `39.66%` (`1 050.0°` left / `690.0°` right) |
| Minimum plan clearance | `99.9 m` |
| Flank clearance | `2 514.0 m` between east climb and west descent |
| Stair hairpins | compound `150 → 68 → 150 m` and `165 → 74 → 165 m` |
| Chapel bend | compound `160 → 88 → 160 m`; apex `−3.40%` |
| 200 W lap (default rider) | `35.74 min` (`2 144 s`) |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.

## Pack metadata

Copy these root fields onto `route.json`.

| Field | Value |
| --- | --- |
| `name` | `Vineyard Terraces` |
| `description` | `A 14.5 km hillside wine-country loop: village launch, terrace staircase climb, ridge traverse over vine rows, chapel descent, and a mill-race return.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `vineyard` |
| `mood` | `cruising` |
| `bots` | `false` |
| `arcade` | `false` |
| `horizon_bearing_rad` | `1.571` |
| `catalog.builtin` | `true` |
| `catalog.order` | `18` |
| `records_key` | `route:vineyard_terraces` |
| `badge_id` | `vineyard_terraces` |
| `layout_seed` | `47` |

`horizon_bearing_rad` `1.571` points north from `+X` toward `+Z`,
toward the ridge and the far hill line.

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

The rider launches east along the village straight. The east climb
flank sits near `x = +2 130 m`. The west descent flank sits near
`x = −1 540 m`. The ridge sits near `z = +2 868 m`.

## Planform

**Asymmetric hillside circuit.** A closed loop around a wine valley.
The south floor holds the village launch and the mill return. The east
flank carries the contour and the Terrace Stair. The north rim carries
the ridge traverse. The west flank carries the chapel descent.

Travel order, eastbound out of the village:

1. Village launch heading east. Church tower and winery ahead.
2. Lower vineyard contour, rising false-flat, mixed left and right.
3. Terrace Stair up the east flank. Hairpin 1 turns left; hairpin 2
   turns right. Balcony bends keep the valley open on the outside.
4. Ridge traverse west over vine rows.
5. Chapel descent south on the west flank.
6. Mill race deck, valley return east, finish arch.

```text
                         N   far hill line
                 ridge traverse ==========
                /                         \
        Terrace Stair                 chapel descent
              /                             \
             |         vine valley            \
             |                                  \
        east contour                       mill race
             |                                  |
        village    *============================+
        launch / finish
                         S
```

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive turns toward `+Z`. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 420.000 | — | — | 0.000 |
| 2 | arc | 250.0 | +20.0 | +0.349066 | 420.000 |
| 3 | line | 136.978 | — | — | 507.267 |
| 4 | arc | 250.0 | -20.0 | -0.349066 | 644.245 |
| 5 | line | 136.978 | — | — | 731.511 |
| 6 | arc | 250.0 | -20.0 | -0.349066 | 868.489 |
| 7 | line | 136.978 | — | — | 955.755 |
| 8 | arc | 250.0 | +20.0 | +0.349066 | 1092.734 |
| 9 | arc | 210.0 | +42.0 | +0.733038 | 1180.000 |
| 10 | arc | 220.0 | +26.0 | +0.453786 | 1333.938 |
| 11 | line | 233.556 | — | — | 1433.771 |
| 12 | arc | 220.0 | -26.0 | -0.453786 | 1667.327 |
| 13 | line | 233.556 | — | — | 1767.160 |
| 14 | arc | 220.0 | -26.0 | -0.453786 | 2000.716 |
| 15 | line | 233.556 | — | — | 2100.549 |
| 16 | arc | 220.0 | +26.0 | +0.453786 | 2334.105 |
| 17 | arc | 185.0 | +48.0 | +0.837758 | 2433.938 |
| 18 | line | 180.000 | — | — | 2588.923 |
| 19 | arc | 200.0 | +18.0 | +0.314159 | 2768.923 |
| 20 | line | 129.558 | — | — | 2831.755 |
| 21 | arc | 200.0 | -18.0 | -0.314159 | 2961.313 |
| 22 | line | 129.558 | — | — | 3024.144 |
| 23 | arc | 200.0 | -18.0 | -0.314159 | 3153.702 |
| 24 | line | 129.558 | — | — | 3216.534 |
| 25 | arc | 200.0 | +18.0 | +0.314159 | 3346.092 |
| 26 | arc | 150.0 | +38.0 | +0.663225 | 3408.924 |
| 27 | arc | 68.0 | +104.0 | +1.815142 | 3508.408 |
| 28 | arc | 150.0 | +36.0 | +0.628319 | 3631.837 |
| 29 | line | 340.000 | — | — | 3726.085 |
| 30 | arc | 210.0 | +20.0 | +0.349066 | 4066.085 |
| 31 | line | 62.262 | — | — | 4139.389 |
| 32 | arc | 210.0 | -20.0 | -0.349066 | 4201.651 |
| 33 | line | 62.262 | — | — | 4274.955 |
| 34 | arc | 210.0 | -20.0 | -0.349066 | 4337.217 |
| 35 | line | 62.262 | — | — | 4410.521 |
| 36 | arc | 210.0 | +20.0 | +0.349066 | 4472.783 |
| 37 | arc | 165.0 | -34.0 | -0.593412 | 4546.087 |
| 38 | arc | 74.0 | -98.0 | -1.710423 | 4644.000 |
| 39 | arc | 165.0 | -32.0 | -0.558505 | 4770.571 |
| 40 | line | 360.000 | — | — | 4862.724 |
| 41 | arc | 215.0 | +22.0 | +0.383972 | 5222.724 |
| 42 | line | 423.261 | — | — | 5305.278 |
| 43 | arc | 215.0 | -22.0 | -0.383972 | 5728.539 |
| 44 | line | 423.261 | — | — | 5811.093 |
| 45 | arc | 215.0 | -22.0 | -0.383972 | 6234.354 |
| 46 | line | 423.261 | — | — | 6316.908 |
| 47 | arc | 215.0 | +22.0 | +0.383972 | 6740.169 |
| 48 | arc | 220.0 | +76.0 | +1.326450 | 6822.723 |
| 49 | arc | 240.0 | +28.0 | +0.488692 | 7114.542 |
| 50 | line | 343.618 | — | — | 7231.828 |
| 51 | arc | 240.0 | -28.0 | -0.488692 | 7575.446 |
| 52 | line | 343.618 | — | — | 7692.732 |
| 53 | arc | 240.0 | -28.0 | -0.488692 | 8036.350 |
| 54 | line | 343.618 | — | — | 8153.637 |
| 55 | arc | 240.0 | +28.0 | +0.488692 | 8497.255 |
| 56 | line | 300.000 | — | — | 8614.541 |
| 57 | arc | 230.0 | +24.0 | +0.418879 | 8914.541 |
| 58 | line | 104.877 | — | — | 9010.883 |
| 59 | arc | 230.0 | -24.0 | -0.418879 | 9115.760 |
| 60 | line | 104.877 | — | — | 9212.102 |
| 61 | arc | 230.0 | -24.0 | -0.418879 | 9316.979 |
| 62 | line | 104.877 | — | — | 9413.321 |
| 63 | arc | 230.0 | +24.0 | +0.418879 | 9518.198 |
| 64 | arc | 205.0 | +90.0 | +1.570796 | 9614.540 |
| 65 | arc | 200.0 | +26.0 | +0.453786 | 9936.553 |
| 66 | line | 345.657 | — | — | 10027.311 |
| 67 | arc | 200.0 | -26.0 | -0.453786 | 10372.968 |
| 68 | line | 345.657 | — | — | 10463.725 |
| 69 | arc | 200.0 | -26.0 | -0.453786 | 10809.382 |
| 70 | line | 345.657 | — | — | 10900.139 |
| 71 | arc | 200.0 | +26.0 | +0.453786 | 11245.796 |
| 72 | arc | 160.0 | -18.0 | -0.314159 | 11336.553 |
| 73 | arc | 88.0 | -44.0 | -0.767945 | 11386.819 |
| 74 | arc | 160.0 | -16.0 | -0.279253 | 11454.398 |
| 75 | arc | 190.0 | +78.0 | +1.361357 | 11499.078 |
| 76 | arc | 205.0 | +24.0 | +0.418879 | 11757.736 |
| 77 | line | 152.173 | — | — | 11843.606 |
| 78 | arc | 205.0 | -24.0 | -0.418879 | 11995.779 |
| 79 | line | 152.173 | — | — | 12081.650 |
| 80 | arc | 205.0 | -24.0 | -0.418879 | 12233.823 |
| 81 | line | 152.173 | — | — | 12319.693 |
| 82 | arc | 205.0 | +24.0 | +0.418879 | 12471.866 |
| 83 | line | 70.396 | — | — | 12557.736 |
| 84 | arc | 210.0 | +90.0 | +1.570796 | 12628.132 |
| 85 | line | 340.000 | — | — | 12957.999 |
| 86 | arc | 250.0 | +16.0 | +0.279253 | 13297.999 |
| 87 | line | 160.249 | — | — | 13367.812 |
| 88 | arc | 250.0 | -16.0 | -0.279253 | 13528.061 |
| 89 | line | 160.249 | — | — | 13597.875 |
| 90 | arc | 250.0 | -16.0 | -0.279253 | 13758.124 |
| 91 | line | 160.249 | — | — | 13827.937 |
| 92 | arc | 250.0 | +16.0 | +0.279253 | 13988.186 |
| 93 | line | 452.739 | — | — | 14057.999 |

Hairpin 1 is steps `26–28`: `150 → 68 → 150 m`, left, `+38° / +104° / +36°`,
from `3 408.924 m` to `3 726.085 m`. Apex sits near `3 570 m`.
Hairpin 2 is steps `37–39`: `165 → 74 → 165 m`, right, `−34° / −98° / −32°`,
from `4 546.087 m` to `4 862.724 m`. Apex sits near `4 707 m`.
The mill deck sits on step `85`, the `340.000 m` straight from
`12 957.999 m` to `13 297.999 m`.

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `0` along the PLAN above:

| Check | Result |
| --- | --- |
| End position | `(−0.000127, −0.001210)` |
| Close gap | `0.001216 m` |
| End heading | `359.999925°` |
| Horizontal length | `14 510.738 m` |
| Left / right | `1 050.0°` / `690.0°` |
| Minority share | `39.66%` |
| Longest straight | `872.739 m` wrapped |
| Straight CV | `0.659` |
| Minimum radius | `68.0 m` |
| Plan clearance (`> 200 m` along-track) | `99.9 m` at `2 236.3` / `4 693.4` |
| Flank clearance | `2 514.0 m` |
| Footprint | `3 877.1 m` east-west by `2 867.9 m` north-south |
| Bounding box | `x −1 746.7 … 2 130.4`, `z 0.0 … 2 867.9` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor and the `80 m` flank target.

## Path atlas

Stations sit every `400–800 m`, plus hairpin apexes, the ridge shelf,
the chapel bend, and the mill deck. Distances are horizontal PLAN
metres. Headings come from a turtle-walk of the PLAN above: `0°` is
east, `90°` is north. Grade is the planning sample interpolated from
the elevation knots. Enclosure is the zone at that distance. The
sightline column names what sits inside the `±25°` forward cone:
church, winery, lower ribbon, ridge vines, chapel, mill race.

| Distance (m) | Heading | Grade | Enclosure | Forward-cone sightline |
| --- | --- | --- | --- | --- |
| 0.0 | `0°` | `+0.00%` | `village-lane` | Church tower; hillside winery on the contour |
| 600.0 | `20.0°` | `+0.67%` | `open` | Contour winery on the right edge of the cone |
| 1 200.0 | `5.5°` | `+1.64%` | `open` | Vine rows; church and contour winery now behind |
| 1 800.0 | `42.0°` | `+2.80%` | `open` | Stair-toe winery ahead |
| 2 400.0 | `33.2°` | `+2.23%` | `open` | Vine rows into the stair toe |
| 3 000.0 | `96.9°` | `+4.78%` | `open-left` | Stair-toe winery |
| 3 570.0 | `179.9°` | `+2.20%` | `open-left` | Ridge vines on the west rim |
| 4 100.0 | `277.3°` | `+8.64%` | `open-right` | Lower ribbon and stair toe below |
| 4 707.0 | `185.2°` | `+2.10%` | `open-right` | Church tower across the valley floor |
| 5 300.0 | `124.6°` | `+6.72%` | `open-left` | Balcony winery; ridge vines at the high point |
| 5 900.0 | `104.0°` | `+8.03%` | `open-left` | Ridge vines at the high point |
| 6 500.0 | `82.0°` | `+7.75%` | `open-left` | Upper vine rows on the stair |
| 7 100.0 | `176.2°` | `+1.63%` | `open-left` | Ridge vines along the westbound shelf |
| 7 700.0 | `180.0°` | `+0.61%` | `open` | Ridge vines on the shelf ahead |
| 8 300.0 | `152.0°` | `+0.02%` | `open` | Ridge vines toward the shelf sign |
| 8 915.0 | `180.1°` | `−0.40%` | `open` | Ridge vines on the westbound shelf |
| 9 500.0 | `156.0°` | `+0.33%` | `open` | Ridge vines on the west rim |
| 10 100.0 | `296.0°` | `−1.68%` | `open-right` | Church far down the valley |
| 10 700.0 | `270.0°` | `−5.38%` | `open-right` | Chapel; mill race and mill winery further down the flank |
| 11 420.0 | `230.4°` | `−3.47%` | `open-right` | Chapel on the left of the bend; valley ahead |
| 12 000.0 | `292.8°` | `−5.91%` | `open-right` | Mill race; mill winery |
| 12 600.0 | `270.0°` | `−8.40%` | `open-right` | West-flank vine rows on the drop |
| 13 048.0 | `0°` | `−1.80%` | `open` | Mill-race deck; church and contour winery ahead |
| 13 600.0 | `0°` | `−7.91%` | `open` | Church; contour winery |
| 14 100.0 | `0°` | `−7.45%` | `village-lane` | Church; finish village |
| 14 510.7 | `0°` | `+0.00%` | `village-lane` | Church tower; hillside winery on the contour |

From the saddle the village launch runs east in a lane, church and
winery already in the cone. The contour then rises through lower vine
rows with mixed kinks and the stair-toe winery growing ahead. On the
Terrace Stair the hairpin apexes ease while the open side looks down
on the lower ribbon and the village floor; balcony pitches keep a
winery or the ridge vines as the next target. The ridge traverse is a
westbound vine shelf with the valley off the beam. The chapel descent
turns south on the west flank, brings the chapel into the cone, then
the mill race and mill winery, and the return runs east under the
church to the finish arch.

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Village launch | `0–1 180 m` | Flat start, sprint, church and winery weenie | `village-lane`, then open village edge | `vineyard_village`; `town_church` vista |
| 2. Vineyard contour | `1 180–2 589 m` | Rising false-flat through lower vine rows | `open`; brief cypress on inside kinks | `mill`; `cypress_allee` |
| 3. Terrace Stair | `2 589–7 115 m` | Staircase climb, two eased hairpins, balcony breathers | Inside terrace cut, then balcony release | `mill` on a balcony; stacked lower ribbon |
| 4. Ridge traverse | `7 115–9 937 m` | Crest saddle and rolling vine ridge | Open crest, `|grade| <= 3%` | `sign` on the ridge shelf |
| 5. Chapel descent | `9 937–12 958 m` | Fast eased drop through the chapel bend | Open valley outside; chapel on the bend | `vineyard_chapel` |
| 6. Mill return | `12 958–14 510.7 m` | Mill race deck, valley ease, finish straight | Open valley, then `village-lane` | `mill`; finish arch |

## Elevation and grade

Closed-loop datum is the village line. High point `302.08 m` at
`7 579 m`. The Terrace Stair from `2 589 m` (`48.27 m`) to `7 115 m`
(`296.51 m`) gains `248.24 m` on a staircase. Hairpin 1 holds `+6.00%`
through the `80 m` approach and `+2.20%` at the apex. Hairpin 2 holds
`+6.20%` through the `80 m` approach and `+2.10%` at the apex.

```text
3D m    grade
    0   .......... village launch, sprint, church weenie
 1180   ##........ lower vineyard false-flat
 2590   ####...... stair toe
 3280   ########.. Terrace Stair +8.20%
 3570   ##........ hairpin 1 apex +2.20%
 3980   #########. stair +8.80%
 4707   ##........ hairpin 2 apex +2.10%
 5860   ########## stair +9.00%
 6480   ########.. upper stair +8.20%
 7115   ##........ ridge lead-in
 7579   .......... high point 302 m
 8915   .......... ridge shelf
 9937   .......... descent opens
11280   ########.. west-flank drop −8.40%
11420   ###....... chapel bend −3.40%
12880   ########.. lower descent −8.40%
13044   ##........ mill race deck −1.80%
14080   #######... valley drop −7.91%
14320   .......... finish ease
14511   .......... finish straight, close 0.00 m
```

Knots below are the generator elevation table. Grade is the planning
sample at that distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 180.0 | 0.06 | +0.00 |
| 420.0 | 0.86 | +0.30 |
| 760.0 | 4.24 | +1.00 |
| 1 180.0 | 11.00 | +1.60 |
| 1 560.0 | 20.10 | +2.40 |
| 1 980.0 | 32.76 | +3.10 |
| 2 360.0 | 40.84 | +2.00 |
| 2 590.0 | 48.27 | +3.30 |
| 2 920.0 | 61.59 | +3.80 |
| 3 280.0 | 89.79 | +8.20 |
| 3 409.0 | 97.25 | +6.00 |
| 3 488.0 | 101.99 | +6.00 |
| 3 508.0 | 102.81 | +4.10 |
| 3 548.0 | 104.45 | +2.20 |
| 3 570.0 | 104.93 | +2.20 |
| 3 632.0 | 106.29 | +2.20 |
| 3 726.0 | 108.55 | +2.40 |
| 3 980.0 | 127.60 | +8.80 |
| 4 280.0 | 152.44 | +8.40 |
| 4 546.0 | 168.59 | +6.20 |
| 4 624.0 | 173.43 | +6.20 |
| 4 644.0 | 174.26 | +4.15 |
| 4 684.0 | 175.92 | +2.10 |
| 4 707.0 | 176.40 | +2.10 |
| 4 771.0 | 177.74 | +2.10 |
| 4 863.0 | 179.86 | +2.30 |
| 5 220.0 | 205.89 | +8.60 |
| 5 480.0 | 214.91 | +2.50 |
| 5 860.0 | 246.55 | +9.00 |
| 6 120.0 | 255.93 | +2.70 |
| 6 480.0 | 283.19 | +8.20 |
| 6 740.0 | 290.43 | +2.40 |
| 7 115.0 | 296.51 | +1.60 |
| 7 579.0 | 302.08 | +1.20 |
| 7 600.0 | 301.89 | +1.20 |
| 8 040.0 | 296.73 | −1.40 |
| 8 480.0 | 300.37 | +1.00 |
| 8 915.0 | 299.09 | −0.40 |
| 9 400.0 | 301.16 | +0.50 |
| 9 937.0 | 298.59 | −0.40 |
| 10 320.0 | 285.17 | −3.40 |
| 11 280.0 | 206.21 | −8.40 |
| 11 337.0 | 202.91 | −5.00 |
| 11 420.0 | 199.77 | −3.47 |
| 11 454.0 | 198.41 | −3.40 |
| 11 758.0 | 184.44 | −4.40 |
| 12 400.0 | 131.31 | −8.40 |
| 12 880.0 | 91.97 | −8.40 |
| 12 958.0 | 88.60 | −3.50 |
| 13 048.0 | 86.64 | −1.80 |
| 13 062.0 | 86.39 | −1.80 |
| 13 298.0 | 68.93 | −7.91 |
| 13 680.0 | 38.70 | −7.91 |
| 14 080.0 | 7.78 | −7.91 |
| 14 240.0 | 1.08 | −4.20 |
| 14 320.0 | 0.08 | −0.40 |
| 14 510.7 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `308.65 m` | pass |
| High point `302.08 m` | pass |
| Grade `−8.40%` to `+9.00%` | pass |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`14 330.7–180 m`) |
| Mill deck `|grade| <= 3.5%` | pass (`−1.80%` on `13 048–13 062 m`) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`7 115–9 928 m`) |
| Hairpin 1 apex ease | pass (`+2.20%` vs `+6.00%` 80 m approach) |
| Hairpin 2 apex ease | pass (`+2.10%` vs `+6.20%` 80 m approach) |
| No `R < 55 m` | pass (min `R 68 m`) |

```text
elev m
 302 |                         ___________
 270 |                       _/           \
 240 |                     _/              \
 210 |                   _/                 \
 180 |                 _/                    \
 150 |               _/                       \
 120 |             _/                          \
  90 |           _/                             \
  60 |        __/                                \
  30 |     __/                                    \___
   0 |____/                                           \____
     0    2.6km      7.1km       9.9km      13.0km    14.5km
          stair      ridge       descent     mill      finish
```

## Power and training curve

Default rider, steady `200 W`, standing start. Times below are planning
estimates from the elevation knots, not a baked `./x course-check`
simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Village launch | `0–1 180 m` | `2.51 min` | `140–160 W` settle; optional sprint, then endurance |
| 2. Vineyard contour | `1 180–2 590 m` | `3.77 min` | `150–170 W` endurance, or `165–180 W` if the day is sweet-spot |
| 3. Terrace Stair | `2 590–7 115 m` | `19.91 min` | `182 W` sweet-spot on the pitches; `150–165 W` on the balconies |
| 4. Ridge traverse | `7 115–9 937 m` | `5.12 min` | `160–180 W` recover, keep cadence |
| 5. Chapel descent | `9 937–12 958 m` | `2.91 min` | `160–190 W`; the trainer will not brake |
| 6. Mill return | `12 958–14 510.7 m` | `1.51 min` | `150–170 W` into the finish |
| **Lap** | **`14 510.7 m`** | **`35.74 min`** | **climbing endurance / sweet-spot staircase** |

200 W speeds sit near `33 km/h` in the village, `9–10 km/h` on the
stair pitches, `24 km/h` on the balconies, and `65 km/h` on the
`−8.4%` drop. Hold the stair at sweet-spot. Use the balconies as the
recoveries.

| Act | Endurance ride | Sweet-spot ride |
| --- | --- | --- |
| 1 Village launch | `140–160 W` | `150–170 W` |
| 2 Vineyard contour | `150–170 W` | `165–180 W` |
| 3 Terrace Stair | `160–175 W` seated | `182 W` on pitches, `155–165 W` on balconies |
| 4 Ridge traverse | `150–170 W` | `165–180 W` |
| 5 Chapel descent | `150–180 W` | `160–190 W` |
| 6 Mill return | `140–160 W` | `150–170 W` |

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `village_terrace_sprint` | Village Terrace Sprint | sprint | `80–320 m` | — |
| `terrace_stair` | Terrace Stair | climb | `2 589–7 115 m` | Cat 2 |
| `mill_race_sprint` | Mill Race Sprint | sprint | `13 020–13 280 m` | — |

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Short one-sided `stone-wall` only on the hairpin terrace, the chapel
bend, and the mill. Village `village-lane` on the launch and finish.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `village_launch` | 0.0 | 420.0 | `village-lane` | `none` | 0.55 | `high` | `none` |
| `village_edge` | 420.0 | 1 180.0 | `open` | `none` | 0.80 | `normal` | `none` |
| `vineyard_contour` | 1 180.0 | 2 588.9 | `open` | `none` | 1.00 | `low` | `none` |
| `stair_toe` | 2 588.9 | 3 408.9 | `open-left` | `right` | 0.85 | `low` | `none` |
| `hairpin1_approach` | 3 408.9 | 3 510.0 | `open-left` | `right` | 0.60 | `low` | `none` |
| `hairpin1_wall` | 3 510.0 | 3 660.0 | `open-left` | `right` | 0.55 | `low` | `stone-wall` |
| `hairpin1_exit` | 3 660.0 | 3 726.1 | `open-left` | `right` | 0.60 | `low` | `none` |
| `mid_stair` | 3 726.1 | 4 546.1 | `open-right` | `left` | 0.80 | `low` | `none` |
| `hairpin2_terrace` | 4 546.1 | 4 862.7 | `open-right` | `left` | 0.60 | `low` | `none` |
| `upper_stair` | 4 862.7 | 7 114.5 | `open-left` | `right` | 0.75 | `low` | `none` |
| `ridge_traverse` | 7 114.5 | 9 936.6 | `open` | `none` | 0.70 | `low` | `none` |
| `upper_descent` | 9 936.6 | 11 336.6 | `open-right` | `left` | 0.70 | `low` | `none` |
| `chapel_approach` | 11 336.6 | 11 380.0 | `open-right` | `left` | 0.55 | `low` | `none` |
| `chapel_wall` | 11 380.0 | 11 520.0 | `open-right` | `left` | 0.50 | `low` | `stone-wall` |
| `chapel_exit` | 11 520.0 | 11 757.7 | `open-right` | `left` | 0.60 | `low` | `none` |
| `lower_descent` | 11 757.7 | 12 958.0 | `open-right` | `left` | 0.75 | `low` | `none` |
| `mill_approach` | 12 958.0 | 13 020.0 | `open` | `none` | 0.65 | `normal` | `none` |
| `mill_wall` | 13 020.0 | 13 180.0 | `open` | `none` | 0.60 | `normal` | `stone-wall` |
| `mill_exit` | 13 180.0 | 13 298.0 | `open` | `none` | 0.65 | `normal` | `none` |
| `valley_return` | 13 298.0 | 14 058.0 | `open` | `none` | 0.80 | `normal` | `none` |
| `village_finish` | 14 058.0 | 14 510.7 | `village-lane` | `none` | 0.50 | `high` | `none` |

Stone-wall spans, all one-sided and short:

| Zone | Span | Length | Side |
| --- | --- | --- | --- |
| `hairpin1_wall` | `3 510.0–3 660.0 m` | `150.0 m` | inside / cut side |
| `chapel_wall` | `11 380.0–11 520.0 m` | `140.0 m` | inside / cut side |
| `mill_wall` | `13 020.0–13 180.0 m` | `160.0 m` | winery side of the deck |

No continuous walls along the stair, ridge, or descent.

## Landmarks

Pins use existing kit ids and the planned kit ids below. One hero per
act sits in the forward cone.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `town_church` | 40.0 | `vista` | 0.0 | 16.0 | false | Act 1 weenie, church tower |
| `vineyard_village` | 90.0 | `right` | 18.0 | 28.0 | false | Act 1 village hero |
| `bunting` | 160.0 | `span` | 0.0 | 8.0 | false | Village colour over the sprint |
| `sign` | 520.0 | `left` | 12.0 | 4.0 | false | Launch milestone |
| `mill` | 980.0 | `right` | 26.0 | 16.0 | false | Hillside winery on the contour |
| `cypress_allee` | 1 820.0 | `left` | 16.0 | 14.0 | true | Act 2 cypress beat |
| `mill` | 3 280.0 | `right` | 24.0 | 16.0 | false | Stair-toe winery |
| `sign` | 3 570.0 | `left` | 12.0 | 4.0 | false | Hairpin 1 milestone |
| `mill` | 5 480.0 | `right` | 26.0 | 16.0 | false | Act 3 balcony winery |
| `sign` | 4 707.0 | `right` | 12.0 | 4.0 | false | Hairpin 2 milestone |
| `sign` | 8 915.0 | `left` | 12.0 | 4.0 | false | Ridge milestone |
| `vineyard_chapel` | 11 420.0 | `left` | 18.0 | 14.0 | false | Act 5 chapel hero |
| `bridge` | 13 055.0 | `span` | 0.0 | 10.0 | false | Mill-race deck |
| `mill` | 13 120.0 | `right` | 22.0 | 16.0 | false | Act 6 winery beside the race |
| `vineyard_village` | 14 280.0 | `right` | 18.0 | 26.0 | false | Finish village |
| `sign` | 14 360.0 | `left` | 12.0 | 4.0 | false | Finish milestone |

`sign` at `8 915.0 m` sits on the ridge shelf and satisfies climb-crest
payoff together with the breather.

## Crossings

One mill-race bridge. Deck sits on step `85`, the `340.000 m` straight,
grade `−1.80%`.

| Field | Value |
| --- | --- |
| `start_m` | `13044.0` |
| `length_m` | `14.0` |
| `drop_m` | `2.4` |
| `style` | `stone-arch` |
| `surface` | `wooden-boards` |

Straight margin: `90.0 m` after the straight start at `12 958.0 m`,
and `236.0 m` before the straight end at `13 298.0 m`. No second
bridge. No grade-separated Figure-8 crossing. No gallery.

## Rivers

No `water_table_y`. One mill race, downhill only, from a west-flank
source to the south world edge.

### `mill_race`

`width_m`: `6.5`. `depth_m`: `1.4`. Crosses under the deck at
`(−1446.7, 0.0)`. Road elevation at the deck is `86.64 m`. Water
under the deck sits at `84.20 m`.

| x | z | water_y |
| --- | --- | --- |
| −1 320.0 | 520.0 | 128.00 |
| −1 360.0 | 360.0 | 112.00 |
| −1 400.0 | 220.0 | 98.00 |
| −1 430.0 | 80.0 | 88.00 |
| −1 446.7 | 0.0 | 84.20 |
| −1 480.0 | −180.0 | 78.00 |
| −1 520.0 | −420.0 | 70.00 |
| −1 560.0 | −720.0 | 61.00 |
| −1 600.0 | −1 100.0 | 52.00 |

`water_y` never increases. The last point leaves rider sight and
reaches the south world edge. No stub beside the deck.

## Kit composition

Each NEW kit lists planned mesh ids and layout.

| Kit id | Layout | Mesh ids |
| --- | --- | --- |
| `vineyard_village` | `straight` | `pp_house_1`, `pp_house_2`, `pp_farmhouse`, `pp_winery`, `pp_fountain`, `pp_cypress_1` |
| `vineyard_chapel` | `roadside` | `pp_vineyard_chapel`, `pp_cypress_1`, `pp_cypress_2`, `pp_stone_wall` |
| `cypress_allee` | `roadside` | `pp_cypress_1`, `pp_cypress_2` |

Scatter and horizon meshes that are not kit pins: `pp_vine_row`,
`pp_vine_clump_a`.

## Models and kits

Reuse only what still reads as a tended wine village. Do not pin
Lonely Road abandoned farmsteads, `barn`, `windmill`, `hay_barn`,
`pasture`, `silo_row`, `farmstead`, `alpine_chapel`, `pass_summit`,
`gondola_terminal`, or `alpine_resort_village`.

**Reuse:**

| Id | Use |
| --- | --- |
| `mill` / alias `winery` | Hillside winery; `pp_winery` already ships |
| `town_church` | Village beacon |
| `pp_house_1`, `pp_house_2`, `pp_farmhouse`, `pp_church`, `pp_fountain` | Village fabric |
| `pp_stone_wall` | Short one-sided terrace, chapel, and mill accents only |
| `pp_bridge` | Mill race deck |
| `sign` | Milestones |
| `bunting` | Village start colour |
| `bridge` | Crossing composer |

**NEW vineyard meshes** (one model, one later one-model-per-pass mesh
author each):

| Mesh id | Role |
| --- | --- |
| `pp_vine_row` | Roadside trellised vine row |
| `pp_vine_clump_a` | Distant vine-row clump |
| `pp_cypress_1` | Italian cypress |
| `pp_cypress_2` | Second cypress silhouette |
| `pp_vineyard_chapel` | Hillside chapel on the descent bend |

**NEW kits:** `vineyard_village`, `vineyard_chapel`, `cypress_allee`.
Landmark pins in this file already use those ids.

## New theme, ground, horizon, audio, climate

There is no vineyard theme today. Vineyard Terraces needs
`godot/themes/vineyard.json`.

| Theme field | Planning target |
| --- | --- |
| Stem | `vineyard` |
| `ground_style` | `vineyard_rows` (new; not `farmland_crops`) |
| `climate` | `temperate`; `snow_becomes_dust: false` |
| `horizon.kind` | `ridge` |
| `horizon.hero_id` | empty; the church and winery are course landmarks |
| `lint.max_straight_m` | `1400` |
| `relief.amplitude_m` | `110` hillside relief, wavelength near `900 m` |
| Scatter altitude | roadside bands must cover ride elevations `0–303 m` |

**Draft vineyard palette.** Hex values are draft and need a later
[art-direction.md](../art-direction.md) lock.

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Sky zenith | `#3E74A8` | Upper wine-country sky |
| Sky horizon | `#E4D7BE` | Warm hill horizon |
| Vine leaf | `#4F6B38` | Row foliage |
| Vine soil | `#8A6A45` | Terrace earth |
| Cypress | `#2C4A34` | Dark verticals |
| Warm plaster | `#E2D0B0` | Village and winery walls |
| Terracotta roof | `#B0573E` | Winery and chapel roofs |
| Terrace stone | `#8C8474` | Short wall accents |

Audio: temperate birds are enough for v1. `stream.ogg` follows the
mill race. Cowbell stays off.

## Engine gaps

| Gap | Why it blocks a honest ship |
| --- | --- |
| `godot/themes/vineyard.json` | Farmland cannot read as hillside wine country |
| `ground_style` `vineyard_rows` | `farmland_crops` paints wheat furrows |
| Vine and cypress scatter meshes | No vine row or cypress ships today |
| `pp_vineyard_chapel` and kit | Alpine chapel is the wrong climate |
| `vineyard_village` kit | `village` carries alpine both-sides walls |
| Hillside relief on the new theme | Farmland `18 m` swells cannot hold a `302 m` climb |
| Art-direction vineyard palette | Farmland table is wheat and prairie haze |

No new crossing style, gallery kind, or kit op is required. Layout,
sightlines, and any new mesh stay on a later one-model-per-pass mesh
author.

## Design-rule checklist

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `35.74 min` lap; stair `19.91 min`; beats `45–90 s` |
| Terrain-coherent routing | Village floor, vineyard contour, terrace stair, ridge, chapel flank |
| Distinct roster identity | Hillside circuit + staircase climb + village-first acts |
| Mixed turns | `39.66%` minority share |
| Straight diversity | Longest `872.739 m`; `CV 0.659` |
| No switchback comb | Two varied eased hairpins, opposite signs, then a balcony |
| Corner easements | `R < 120 m` flanked by `R_ease >= 1.8 × R` |
| Hairpin breathers | Apex `+2.20%` and `+2.10%` versus `+6.00%` and `+6.20%` 80 m approaches |
| Safe descents | Floor `−8.40%`; chapel apex `−3.40%`; min `R 68 m` |
| Crossing deck | Mill race on a straight, `−1.80%` |
| Start / finish flat | `>= 150 m` of `|grade| <= 0.5%` straddling `0` |
| Crest payoff | `|grade| <= 3%` from `7 115 m` to `9 928 m` |
| Plan clearance | `99.9 m`; flanks `2 514.0 m` apart |
| Furniture restraint | Default `none`; stone-wall `150 m`, `140 m`, and `160 m` |
| Water downhill | One mill race that only falls |
| Review gate | Geometry is specified; theme, kits, and meshes still land before a strict pass |

## Implementation order (later)

This file does not start that work. When a later session implements
the course, the order is:

1. Theme `vineyard`, `vineyard_rows` ground, palette lock, hillside
   relief, `1400 m` straight cap.
2. New meshes and kits.
3. Mill-race hydrology and the valley crossing.
4. Generator under `courses/vineyard_terraces/`, then
   `godot/routes/vineyard_terraces/route.json`.
5. `./x course-check --strict`, review sheets, `./x course-shots`,
   helicopter frames at the mill deck, and a [course.md](../course.md)
   row.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[course.md](../course.md), [art-direction.md](../art-direction.md),
or any other doc. It does not register `vineyard_terraces` in the
picker. Prairie wheat, abandoned farmsteads, a Figure-8 underpass, a
snow col, continuous terrace walls, and a lake basin stay off this
road.
