# Fjord Shelf

> **Status:** Implemented and polished (`courses/fjord_shelf/generate.rs`,
> `godot/routes/fjord_shelf/route.json`, `godot/themes/fjord.json`,
> `godot/assets/manifests/fjord.json`, and `godot/kits/` fjord kits).
> Note on right-handed Y-up sides: travelling north along the east shelf puts
> the drowned fjord interior on the rider's **right** (`open-right`,
> `cut_side: left`) and the blasted wet-slate mountain wall on the rider's
> **left**, matching the three downhill streams (`ferry_brook`, `shelf_beck`,
> `crest_gill`) and `Field::set_fjord_basin`.

Working title **Fjord Shelf**. Proposed id `fjord_shelf`. This is a new
cold coastal mountain road: deep fjord water on one side, a blasted
cliff cut on the other, a shelf traverse, one rock tunnel, a ferry
village launch, and a shelf-stair climb. Penguin Pass already owns the
alpine grand-tour col. Millbrook Crossing owns the alpine town and lake
Figure-8. [Tidewater Headland](tidewater-headland.md) is a separate
planning ride on sand, tide, and a lollipop headland. Fjord Shelf stays
cold, steep, and cliff-bound.

Binding rules: [course-design.md](../course-design.md),
[course.md](../course.md), [course-lessons.md](../course-lessons.md)
(section 8), [art-direction.md](../art-direction.md) alpine palette as
the wrong-climate baseline, [world.md](../world.md). Theme baseline
read for this plan: [`godot/themes/alpine.json`](../../godot/themes/alpine.json)
and the alpine kits under [`godot/kits/`](../../godot/kits/).

A later `courses/fjord_shelf/generate.rs` can copy the pack fields,
start pose, PLAN, elevation knots, zones, pins, crossings, rivers,
gallery, cliffs, and branch roads from this file. Engine slices for a
fjord water table and a `fjord` horizon still land first. The course
geometry itself is fully specified.

## Ride story

The rider leaves a ferry village on a flat quay straight, with the far
fjord wall and a harbour light already in the forward cone. The road
takes the east shelf: dark water on the left, a wet cliff cut on the
right, and a rising contour that lets tempo settle. A beck drops from
the wall, crosses under a short stone deck, and joins the fjord. The
Shelf Stair then climbs the same wall in pitches and balcony breathers,
with one eased hairpin and stacked overlooks of the lower shelf. The
crest is a high turf balcony above the fjord, still below any snow
line. A fast shelf descent eases before the headland bore, runs an
80 m rock tunnel, and keeps carving down the outer wall. The last drop
meets the quay, the ferry pier, and the finish arch. The lap is an
indoor tempo climb with a fast shelf release.

## Identity

| Field | Plan |
| --- | --- |
| Id | `fjord_shelf` |
| Name | Fjord Shelf |
| Kind | paved `road` |
| Closed | `true` |
| Theme stem | `fjord` (new) |
| Mood | `energetic` |
| Bots | `true` |
| Arcade | `true` (default) |
| Training use | sustained tempo climb, then a fast shelf descent |

**Mood `energetic`.** The Shelf Stair is a Cat 2 tempo block and the
descent runs near `65 km/h`. Harbour crowds and a pace group fit that
effort. Tidewater Headland already plans `cruising` for a beach tempo
lap. Lonely Road keeps `solitary`.

**Bots `true`.** A ferry quay and a cliff shelf can hold a small pace
group. Draft on the descent is part of the ride. Tuning Loop keeps bots
off so trainer speed checks stay clean; this course is a workout loop.

A default indoor session is one lap at the suggested powers, about
`36 min` at a steady `200 W`, or two laps as a long climb day.

## Why the theme stem is `fjord`

Alpine is the wrong climate and horizon for this road. Shipping
[`alpine.json`](../../godot/themes/alpine.json) paints a temperate
meadow that turns cold only above `180 m`, a `580 m` snow line, Mount
Penguin and alpine massifs, broadleaf and pine scatter, willow dock
trees, alpine birds, and a cowbell. The harbour sits at `0.00 m`, so
alpine crowds would read as a valley resort. The crest at `317.96 m`
would stay green meadow under that snow line, which still leaves Swiss
chalets, hay barns, a gondola, and a snow-col kit language on a ferry
quay.

Gaps that remain even if a later slice recoloured alpine:

| Alpine field | Why it fails on Fjord Shelf |
| --- | --- |
| `horizon.hero_id` `pp_mount_penguin` | Inland snow horn, not a far fjord wall |
| `ground_style` `alpine_meadow` | Warm pasture, not cold turf and wet slate |
| Scatter `pp_pine_*` / `pp_broadleaf_*` | Valley forest, not dark coastal spruce |
| `water.dock_tree_id` `pp_willow_2` | Lake willow on a salt quay |
| `audio` alpine-breeze / alpine-birds | Cowbell profile; no gale or gulls |
| Kits `alpine_resort_village`, `pass_summit`, `gondola_terminal`, `hay_barn` | Resort, snow plaza, lift, hay |

`fjord` is the planned stem. An unknown stem today falls back to alpine
meadow, a ridge horizon, a `1 500 m` straight cap, and temperate crowds
([`pp-theme`](../../crates/pp-theme/src/theme.rs) name defaults). The
theme file has to land before the generator.

## Roster distinctness

Each shipped loop is a different road. Fjord Shelf changes planform,
elevation signature, and act order together. It also stays off the
Tidewater Headland beach plan.

| Loop | What it is | How Fjord Shelf differs |
| --- | --- | --- |
| Penguin Pass | Alpine grand tour from a Swiss resort to snowy Col du Pingouin, then a canyon descent | Ferry-village datum, fjord wall, shelf stair, high turf balcony, no snow col, no resort start |
| Millbrook Crossing | Alpine Figure-8 town and inland lake, grade-separated rock tunnel | Open fjord ring, no Figure-8, no lake basin, tunnel is a descent bore rather than an underpass |
| Redrock Caldera | Desert Figure-8 oasis and mesa | Cold cliff coast; no oasis, no adobe, no mesa volcano |
| Lonely Road | Solitary inland prairie highway, gentle swells | Closed cliff ring, harbour, real climb, bots on |
| Welcome to the Jungle | Tropical karst ring that starts on the crest and descends first | Starts at the ferry quay, climbs mid-lap, fjord table rather than a karst river |
| Tuning Loop | True-flat farmland calibration circuit | Climbing coastal workout with `318.0 m` of ascent |
| Tidewater Headland (planning) | Sand, tide, lollipop headland, lighthouse crest, `coast` stem | Deep fjord, cliff cut, turf and spruce, no strand, no dunes, no beach huts, `fjord` stem |

Structural axes versus the roster:

1. **Planform:** asymmetric fjord-wall ring around a drowned valley.
   The outbound shelf and the return shelf sit on opposite walls. This
   is a closed ring, not a Figure-8, not a prairie S-loop, not a
   crest-start karst ring, and not a lollipop headland.
2. **Elevation:** one sustained staircase tempo climb (`+7.20%` to
   `+7.40%`) to a high shelf, then a fast cliff descent. Penguin Pass
   builds to a snow col. Tidewater Headland uses strand rollers and a
   shorter Cat 3. Millbrook stays a `71.0 m` town hump.
3. **Act order:** ferry launch, water-side shelf traverse, shelf stair,
   high-shelf crest, tunnel descent, quay return. Penguin Pass starts
   in a resort and finishes its climbing story on a snow ridge.
   Welcome to the Jungle starts on the crest. Tidewater Headland runs
   beach rollers before its headland climb.

## Spec numbers

Ride elevation is metres above the start line. Grade is derived from
the stored `[x, y, z]` centreline. Horizontal length below is the
turtle-walk PLAN length; 3D lap length is baked later from the
centreline. Do not store `grade` beside that centreline.

| | |
| --- | --- |
| Horizontal PLAN length | `14 415.967 m` |
| 3D length estimate | `14 434.3 m` (bake later) |
| Total ascent | `318.0 m` (equals the descent) |
| Start elevation | `0.00 m` at the ferry line |
| Crest elevation | `317.96 m` at `7 188.0 m` |
| Grade | `−7.80%` to `+7.40%` |
| Fjord `water_table_y` | `−2.20 m` (quay road sits `2.20 m` above the fjord plane) |
| Start / finish flat | `|grade| <= 0.5%` from `14 196.0 m` through `220.0 m` |
| Longest straight | `820.0 m` wrapped start/finish (`420.000 + 400.000`) |
| Minority turn share | `38.78%` (`982.0°` left / `622.0°` right) |
| Minimum plan clearance | `101.8 m` |
| Stair hairpin | compound `150 → 72 → 150 m` |
| Descent bends | `R >= 135 m`; ease to `−5.00%` for `140 m` before the `−8%` pitch ends |
| 200 W lap (default rider) | `35.68 min` |

Default rider: `75 kg` + `9 kg` bike, `CdA 0.32 m²`, `Crr 0.004`.

## Pack metadata

Shipped `catalog.order` values are `0`, `1`, `2`, `13`, `14`, and
`15`. Tidewater Headland proposes `16`. Proposed order `19` does not
collide. Copy these root fields onto `route.json`.

| Field | Value |
| --- | --- |
| `name` | `Fjord Shelf` |
| `description` | `A 14.4 km cold fjord ring: ferry quay, cliff-shelf traverse, Shelf Stair to a turf balcony, rock-tunnel descent, and a quay return.` |
| `closed` | `true` |
| `kind` | `road` |
| `theme` | `fjord` |
| `mood` | `energetic` |
| `bots` | `true` |
| `arcade` | `true` |
| `horizon_bearing_rad` | `1.800028` |
| `water_table_y` | `-2.20` |
| `catalog.builtin` | `true` |
| `catalog.order` | `19` |
| `records_key` | `route:fjord_shelf` |
| `badge_id` | `fjord_shelf` |
| `layout_seed` | `41` |

`horizon_bearing_rad` points from the start toward the far fjord wall
at `(-700, 3000)` (`atan2(z, x)` from `+X` toward `+Z`).

## Start pose

Coordinates: metres, right-handed, **Y up**, **X east**, **Z north**.
Heading `0` points toward `+X`. A positive arc angle turns left
(toward `+Z` when facing `+X`).

| Field | Value |
| --- | --- |
| `start.x` | `0.0` |
| `start.z` | `0.0` |
| `start.heading_rad` | `1.5707963267948966` |

The rider launches north along the ferry quay. Fjord water sits on the
left (west) of the east shelf and on the left of the west-wall return.

## Planform

**Asymmetric fjord-wall ring.** A closed loop around a drowned valley.
The east wall carries the launch, the shelf traverse, and the stair.
The north rim carries the crest balcony. The west wall carries the
fast return and the rock tunnel. The two shelves stay separate roads
so the lap never reuses the same carriageway and never crosses itself.

Travel order, counter-clockwise around the fjord:

1. Ferry launch heading north on the quay. Fjord water on the left
   (west). Village and cliff on the right.
2. East shelf traverse, still water-left and cliff-right, with contour
   kinks that flip turn sign.
3. Shelf Stair up the same wall. The compound hairpin steps inland.
   Exposed bends keep the fjord open on the outside.
4. High-shelf crest westbound on the north rim. Water remains the drop
   side.
5. West-wall descent: eased lead-in, 80 m rock tunnel, eased exit.
6. South quay eastbound, then the finish straight north into the arch.

The lap is counter-clockwise, so left turns dominate on the rim and
return. Water stays on the left. An exposed fjord bend is a **right**
turn: the road bows inland and the water sits on the outside of the
curve. Left turns restore heading and close the rim. Minority share is
`38.78%`. No single-sign oval. No parallel switchback comb. The only
`R < 120 m` bend is the `72 m` stair hairpin, flanked by `150 m`
easements of the same sign (`1.8 × 72 = 129.6 m`). Every descent bend
has `R >= 135 m`.

```text
                         N   far fjord wall
                 high shelf crest ========
                /                         \
        Shelf Stair                    west descent
              /                         rock tunnel
             |                               |
             |         ~~~~~~~~~~~~~~         |
             |        ~   FJORD WATER ~        |
             |         ~~~~~~~~~~~~~~           |
             |                                   |
        east shelf                          west wall
             |                                   |
        ferry quay  *============================+
        launch / finish
                         S
```

Ferry quay at the origin, east shelf near `x = +350 … +1 510 m`, north
rim near `z = +4 006 m`, west wall near `x = −450 … −1 008 m`, south
quay near `z = −701 m`.

## Horizontal PLAN

Copy this sequence into the generator. `line` lengths are metres.
`arc` angles are degrees in the table and radians in the last column;
positive is left. Distances are horizontal PLAN metres from the start.

| Step | Type | Length (m) / R (m) | Angle (deg) | Angle (rad) | Start (m) |
| --- | --- | --- | --- | --- | --- |
| 1 | line | 420.000 | — | — | 0.000 |
| 2 | arc | 240.0 | −18.0 | −0.314159 | 420.000 |
| 3 | line | 168.000 | — | — | 495.398 |
| 4 | arc | 240.0 | +18.0 | +0.314159 | 663.398 |
| 5 | line | 146.000 | — | — | 738.796 |
| 6 | arc | 260.0 | −26.0 | −0.453786 | 884.796 |
| 7 | line | 188.000 | — | — | 1002.781 |
| 8 | arc | 260.0 | +26.0 | +0.453786 | 1190.781 |
| 9 | line | 176.000 | — | — | 1308.765 |
| 10 | arc | 220.0 | −30.0 | −0.523599 | 1484.765 |
| 11 | line | 154.000 | — | — | 1599.957 |
| 12 | arc | 220.0 | +30.0 | +0.523599 | 1753.957 |
| 13 | line | 210.000 | — | — | 1869.148 |
| 14 | arc | 200.0 | −28.0 | −0.488692 | 2079.148 |
| 15 | line | 132.000 | — | — | 2176.887 |
| 16 | arc | 200.0 | +28.0 | +0.488692 | 2308.887 |
| 17 | line | 148.000 | — | — | 2406.625 |
| 18 | arc | 240.0 | −32.0 | −0.558505 | 2554.625 |
| 19 | line | 166.000 | — | — | 2688.667 |
| 20 | arc | 240.0 | +32.0 | +0.558505 | 2854.667 |
| 21 | line | 124.000 | — | — | 2988.708 |
| 22 | arc | 215.0 | −24.0 | −0.418879 | 3112.708 |
| 23 | line | 158.000 | — | — | 3202.767 |
| 24 | arc | 215.0 | +24.0 | +0.418879 | 3360.767 |
| 25 | line | 172.000 | — | — | 3450.826 |
| 26 | arc | 180.0 | −16.0 | −0.279253 | 3622.826 |
| 27 | line | 118.000 | — | — | 3673.091 |
| 28 | arc | 180.0 | +16.0 | +0.279253 | 3791.091 |
| 29 | line | 96.000 | — | — | 3841.357 |
| 30 | arc | 150.0 | −40.0 | −0.698132 | 3937.357 |
| 31 | arc | 72.0 | −100.0 | −1.745329 | 4042.077 |
| 32 | arc | 150.0 | −40.0 | −0.698132 | 4167.740 |
| 33 | line | 84.000 | — | — | 4272.460 |
| 34 | arc | 165.0 | +20.0 | +0.349066 | 4356.460 |
| 35 | line | 110.000 | — | — | 4414.056 |
| 36 | arc | 165.0 | −20.0 | −0.349066 | 4524.056 |
| 37 | line | 128.000 | — | — | 4581.652 |
| 38 | arc | 160.0 | +18.0 | +0.314159 | 4709.652 |
| 39 | line | 102.000 | — | — | 4759.917 |
| 40 | arc | 160.0 | −18.0 | −0.314159 | 4861.917 |
| 41 | line | 96.000 | — | — | 4912.183 |
| 42 | arc | 190.0 | +36.0 | +0.628319 | 5008.183 |
| 43 | arc | 210.0 | +38.0 | +0.663225 | 5127.563 |
| 44 | arc | 200.0 | +34.0 | +0.593412 | 5266.841 |
| 45 | arc | 185.0 | +36.0 | +0.628319 | 5385.523 |
| 46 | arc | 195.0 | +36.0 | +0.628319 | 5501.762 |
| 47 | line | 140.000 | — | — | 5624.284 |
| 48 | arc | 220.0 | −18.0 | −0.314159 | 5764.284 |
| 49 | line | 156.000 | — | — | 5833.399 |
| 50 | arc | 220.0 | +18.0 | +0.314159 | 5989.399 |
| 51 | line | 188.000 | — | — | 6058.514 |
| 52 | arc | 260.0 | +42.0 | +0.733038 | 6246.514 |
| 53 | line | 96.000 | — | — | 6437.104 |
| 54 | arc | 280.0 | +48.0 | +0.837758 | 6533.104 |
| 55 | line | 420.000 | — | — | 6767.676 |
| 56 | arc | 300.0 | −12.0 | −0.209440 | 7187.676 |
| 57 | line | 180.000 | — | — | 7250.508 |
| 58 | arc | 300.0 | +12.0 | +0.209440 | 7430.508 |
| 59 | line | 210.000 | — | — | 7493.340 |
| 60 | line | 220.000 | — | — | 7703.340 |
| 61 | arc | 250.0 | +44.0 | +0.767945 | 7923.340 |
| 62 | line | 112.000 | — | — | 8115.326 |
| 63 | arc | 230.0 | +46.0 | +0.802851 | 8227.326 |
| 64 | arc | 140.0 | −24.0 | −0.418879 | 8411.982 |
| 65 | line | 168.000 | — | — | 8470.625 |
| 66 | arc | 140.0 | +24.0 | +0.418879 | 8638.625 |
| 67 | line | 134.000 | — | — | 8697.268 |
| 68 | arc | 160.0 | −22.0 | −0.383972 | 8831.268 |
| 69 | line | 210.000 | — | — | 8892.704 |
| 70 | arc | 160.0 | +22.0 | +0.383972 | 9102.704 |
| 71 | line | 126.000 | — | — | 9164.139 |
| 72 | arc | 145.0 | −28.0 | −0.488692 | 9290.139 |
| 73 | line | 118.000 | — | — | 9361.000 |
| 74 | arc | 145.0 | +28.0 | +0.488692 | 9479.000 |
| 75 | line | 152.000 | — | — | 9549.860 |
| 76 | arc | 135.0 | −20.0 | −0.349066 | 9701.860 |
| 77 | line | 144.000 | — | — | 9748.984 |
| 78 | arc | 135.0 | +20.0 | +0.349066 | 9892.984 |
| 79 | line | 176.000 | — | — | 9940.108 |
| 80 | arc | 165.0 | −26.0 | −0.453786 | 10116.108 |
| 81 | line | 128.000 | — | — | 10190.982 |
| 82 | arc | 165.0 | +26.0 | +0.453786 | 10318.982 |
| 83 | line | 138.000 | — | — | 10393.857 |
| 84 | arc | 148.0 | −24.0 | −0.418879 | 10531.857 |
| 85 | line | 160.000 | — | — | 10593.851 |
| 86 | arc | 148.0 | +24.0 | +0.418879 | 10753.851 |
| 87 | line | 122.000 | — | — | 10815.845 |
| 88 | arc | 155.0 | −22.0 | −0.383972 | 10937.845 |
| 89 | line | 146.000 | — | — | 10997.361 |
| 90 | arc | 155.0 | +22.0 | +0.383972 | 11143.361 |
| 91 | line | 132.000 | — | — | 11202.877 |
| 92 | arc | 150.0 | −18.0 | −0.314159 | 11334.877 |
| 93 | line | 142.000 | — | — | 11382.001 |
| 94 | arc | 150.0 | +18.0 | +0.314159 | 11524.001 |
| 95 | line | 128.000 | — | — | 11571.124 |
| 96 | arc | 154.0 | −16.0 | −0.279253 | 11699.124 |
| 97 | line | 110.000 | — | — | 11742.129 |
| 98 | arc | 154.0 | +16.0 | +0.279253 | 11852.129 |
| 99 | line | 790.394 | — | — | 11895.134 |
| 100 | arc | 230.0 | +46.0 | +0.802851 | 12685.528 |
| 101 | line | 96.000 | — | — | 12870.184 |
| 102 | arc | 240.0 | +44.0 | +0.767945 | 12966.184 |
| 103 | line | 406.768 | — | — | 13150.491 |
| 104 | arc | 220.0 | +42.0 | +0.733038 | 13557.259 |
| 105 | line | 88.000 | — | — | 13718.527 |
| 106 | arc | 250.0 | +48.0 | +0.837758 | 13806.527 |
| 107 | line | 400.000 | — | — | 14015.967 |

PLAN marks for later elevation and pins:

| Mark | Distance (m) | Pose |
| --- | --- | --- |
| Start / ferry quay | `0` | `(0.00, 0.00)`, heading `90°` |
| Ferry brook deck | `203` | `(0.00, 203.00)`, heading `90°` |
| Shelf beck deck | `1 977` | `(346.40, 1 908.25)`, heading `90°` |
| Hairpin entry | `3 937.4` | `(764.00, 3 781.41)`, heading `90°` |
| Hairpin apex | `4 105` | `(854.34, 3 903.91)`, heading `0°` |
| Crest straight | `6 767.7–7 187.7` | westbound north rim, `z = 4 005.69` |
| Crest gill deck | `6 942` | `(1 000.49, 4 005.69)`, heading `180°` |
| West wall | `8 412` | `(−300.46, 3 742.79)`, heading `270°` |
| Rock tunnel | `8 973–9 053` | `(−434.73, 3 207.06)` to `(−464.69, 3 132.89)` |
| South quay | `13 150.5` | `(−702.10, −701.17)`, heading `0°` |
| Finish straight | `14 016.0` | `(0.00, −400.00)`, heading `90°` |

### Turtle-walk proof

A 2 m turtle from `(0, 0)` heading `1.5707963267948966` along the PLAN
above:

| Check | Result |
| --- | --- |
| End position | `(0.000646, 0.000483)` |
| Close gap | `0.000807 m` |
| End heading | `90.000000°` |
| Horizontal length | `14 415.967 m` |
| Left / right | `982.0°` / `622.0°` |
| Minority share | `38.78%` |
| Longest straight | `820.0 m` wrapped |
| Straight CV | `0.800` |
| Minimum radius | `72.0 m` |
| Descent minimum radius | `135.0 m` |
| Plan clearance (`> 200 m` along-track) | `101.8 m` at `4 103.9` / `7 087.7` |
| Footprint | `2 522.0 m` east-west by `4 757.4 m` north-south |
| Bounding box | `x −1 008.1 … 1 513.9`, `z −701.2 … 4 056.2` |

The loop closes. Mixed turns clear the `25%` design target. Clearance
clears the `25 m` error floor and the `80 m` shelf-separation target.
The stair hairpin is the only `R < 120 m` bend. Descent bends stay at
or above `135 m`.

## Path atlas

Stations sit every `400–800 m`, plus the shelf beck deck, the stair
hairpin apex, the crest, both tunnel portals, and the south quay.
Headings come from a turtle-walk of the PLAN above. Grade is the
authored span at that distance. Enclosure follows the zone table.
Water side is the drowned-valley side of the carriageway. The
forward-cone column is the `±25°` sightline: far wall, harbour light,
stacks, bothy, and tunnel mouth, plus the road picture when those
heroes sit off the cone.

| Distance (m) | Heading | Grade | Enclosure | Water side | Forward-cone sightline |
| --- | --- | --- | --- | --- | --- |
| 0.0 | `90°` | `+0.00%` | `village-lane` | left | far wall; harbour light; basin stacks |
| 600.0 | `72°` | `+1.60%` | `open-left` | left | fjord stacks; bothy on the high shelf |
| 1 200.0 | `66°` | `+4.40%` | `open-left` | left | fjord stacks; bothy |
| 1 800.0 | `72°` | `+4.40%` | `open-left` | left | fjord stacks; bothy |
| 1 977.0 | `90°` | `+1.60%` | `open-left` | left | beck deck; fjord stacks; bothy |
| 2 400.0 | `88°` | `+5.20%` | `open-left` | left | fjord stacks; bothy |
| 3 000.0 | `90°` | `+5.20%` | `open-left` | left | bothy on the crest |
| 3 600.0 | `90°` | `+5.20%` | `open-left` | left | bothy; hairpin cliff |
| 4 105.0 | `0°` | `+4.60%` | `open-left` | left | inland hairpin; fjord on the outside |
| 4 800.0 | `288°` | `+3.20%` | `open-left` | left | turf hamlet; harbour light |
| 5 400.0 | `22°` | `+7.40%` | `open-left` | left | stair cliff; fjord left |
| 6 000.0 | `75°` | `+7.40%` | `open-left` | left | upper stair; cliff cut |
| 6 600.0 | `146°` | `+2.60%` | `open-left` | left | high rim; fjord |
| 7 188.0 | `180°` | `+0.40%` | `open-left` | left | fjord; descent stacks |
| 7 800.0 | `180°` | `−0.20%` | `open-left` | left | west-wall rim; fjord |
| 8 400.0 | `267°` | `−5.40%` | `open-left` | left | far wall; fjord stacks; tunnel mouth |
| 8 973.0 | `248°` | `−3.20%` | `canyon-cut` | left | tunnel mouth |
| 9 053.0 | `248°` | `−3.20%` | `canyon-cut` | left | tunnel exit; west wall |
| 9 600.0 | `270°` | `−7.80%` | `open-left` | left | harbour light across the fjord; west-wall hamlet |
| 10 200.0 | `244°` | `−5.00%` | `open-left` | left | west-wall hamlet |
| 10 800.0 | `264°` | `−6.60%` | `open-left` | left | west-wall hamlet; ferry village |
| 11 400.0 | `252°` | `−4.40%` | `open-left` | left | west wall; fjord |
| 12 000.0 | `270°` | `−4.40%` | `open-left` | left | west wall; south quay ahead |
| 12 600.0 | `270°` | `−4.40%` | `open-left` | left | south quay turn; fjord |
| 13 150.5 | `0°` | `−3.77%` | `open-left` | left | ferry village; quay |
| 13 800.0 | `42°` | `−1.20%` | `open-left` | left | finish bend; quay |

From the saddle the lap reads as a closed fjord ring. The ferry launch
holds the far wall and harbour light in the forward cone, with water
on the left of the quay. The shelf traverse keeps that water-left,
cliff-right picture: stacks sit in the basin, and the bothy is already
a small mark on the high rim. After the hairpin the stair turns across
the wall; balcony pitches look down on the lower shelf and the beck,
then the road climbs again toward the bothy. The high rim is a turf
balcony over the fjord, bothy inland of the overlook parapet. The bore
compresses the west wall, and the tunnel mouth sits in the cone on the
eased lead-in. The west-wall descent opens the fjord again, with the
harbour light and ferry village returning across the water. The south
quay then turns east into the finish straight and the arch.

## Acts

Distances are horizontal PLAN metres. Visual beats stay inside
`45–90 s` at simulated 200 W.

| Act | Distance | Role | Enclosure / release | Hero landmark |
| --- | --- | --- | --- | --- |
| 1. Ferry launch | `0–980 m` | Flat quay, brook bridge, sprint, first sight of the far wall | `village-lane` ferry street, then open quay | `harbour_light`; `ferry_village` |
| 2. Fjord shelf traverse | `980–3 623 m` | Rising contour, water left, cliff right | `open-left`, `cut_side: right`; beck deck release | `fjord_boathouse`; `shelf_beck`; `fjord_stacks` |
| 3. Shelf Stair | `3 623–6 246 m` | Sustained staircase climb with balcony breathers | Cliff-cut compression, then balcony release | `turf_hamlet`; stacked lower shelf in view |
| 4. High shelf crest | `6 246–8 227 m` | Turf balcony over the fjord | Open crest, `|grade| <= 3%` | `turf_bothy`; crest gill viaduct |
| 5. Fast shelf descent | `8 227–12 686 m` | Fast eased drop, tunnel, outer wall | Open fjord outside; tunnel compression | Tunnel portals; `fjord_stacks` |
| 6. Quay return | `12 686–14 416 m` | Last drop, ease, finish straight | Open wall, then `village-lane` | `ferry_village`; finish arch |

Act 1 puts the far wall and harbour light in the start sightline. Act 4
holds a crest breather of `1 155 m` (`6 768–7 923 m`) at
`|grade| <= 0.40%` before the descent steepens past `−4%`. The Shelf
Stair lets the rider look down on the Act 2 ribbon and the fjord floor.

## Elevation and grade

Closed-loop datum is the ferry line. Crest `317.96 m` at `7 188.0 m`.
The Shelf Stair from `3 623 m` (`131.91 m`) to `6 246 m` (`299.27 m`)
gains `167.4 m` on a staircase: `+7.40%`, hairpin ease `+4.60%`,
balcony, `+7.40%`, balcony, then `+7.40%`. Hairpin approach is
`+7.40%`; apex grade is `+4.60%` (`2.80` points gentler).

```text
3D m    grade
    0   .......... ferry quay, brook bridge, sprint
  420   #......... quay rise to the east shelf
  980   ####...... shelf contour along the fjord
 1869   ##........ shelf beck approach and stone deck
 2079   #####..... east contour, water left, cliff right
 3623   #######... Shelf Stair, first pitch
 3937   #####..... hairpin ease +4.60%
 4272   #######... upper stair
 4862   ###....... balcony
 5624   #######... stair continues
 5764   ###....... balcony
 6246   #######... upper stair +7.40%
 6437   ###....... crest lead-in
 6768   .......... high shelf crest / viaduct
 7923   ##........ crest ease into the drop
 8412   #####..... west-wall descent opens
 8893   #####..... tunnel lead-in −5.00%
 8973   ###....... 80 m rock tunnel −3.20%
 9164   #####..... tunnel exit
10116   ########.. steepest eased drop −7.80%
10256   #####..... bend ease −5.00%
11335   ######.... lower west shelf
12686   ####...... quay drop
13557   ###....... return ease
14016   #......... finish ease −1.20%
14196   .......... finish straight
```

Knots below are the generator elevation table. Distances are
horizontal PLAN metres. Grade is the authored span grade at that
distance.

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0.0 | 0.00 | +0.00 |
| 220.0 | 0.00 | +0.00 |
| 420.0 | 0.00 | +0.00 |
| 980.0 | 8.96 | +1.60 |
| 1 869.0 | 48.08 | +4.40 |
| 1 960.0 | 49.71 | +1.80 |
| 2 079.0 | 51.62 | +1.60 |
| 3 623.0 | 131.91 | +5.20 |
| 3 937.0 | 155.14 | +7.40 |
| 4 042.0 | 159.97 | +4.60 |
| 4 168.0 | 165.77 | +4.60 |
| 4 272.0 | 170.55 | +4.60 |
| 4 582.0 | 193.49 | +7.40 |
| 4 862.0 | 202.45 | +3.20 |
| 5 624.0 | 258.84 | +7.40 |
| 5 764.0 | 263.60 | +3.40 |
| 6 246.0 | 299.27 | +7.40 |
| 6 437.0 | 307.67 | +4.40 |
| 6 768.0 | 316.28 | +2.60 |
| 7 188.0 | 317.96 | +0.40 |
| 7 923.0 | 316.49 | −0.20 |
| 8 227.0 | 307.98 | −2.80 |
| 8 412.0 | 297.99 | −5.40 |
| 8 893.0 | 263.35 | −7.20 |
| 8 973.0 | 259.35 | −5.00 |
| 9 053.0 | 256.79 | −3.20 |
| 9 164.0 | 251.02 | −5.20 |
| 10 116.0 | 176.77 | −7.80 |
| 10 256.0 | 169.77 | −5.00 |
| 11 335.0 | 98.55 | −6.60 |
| 12 686.0 | 39.11 | −4.40 |
| 13 557.0 | 6.23 | −3.77 |
| 14 016.0 | 0.72 | −1.20 |
| 14 196.0 | 0.00 | −0.40 |
| 14 415.967 | 0.00 | +0.00 |

Checks against this table:

| Check | Result |
| --- | --- |
| Closes at `0.00 m` | pass |
| Ascent `318.0 m` | pass (`317.96 m` crest) |
| Crest `317.96 m` | pass |
| Grade `−7.80%` to `+7.40%` | pass |
| Start/finish `|grade| <= 0.5%` for `>= 150 m` straddling `0` | pass (`14 196–220 m`; wrap `440 m`) |
| Ferry brook deck `|grade| <= 3.5%` | pass (`0.00%` on `196–210 m`) |
| Shelf beck deck `|grade| <= 3.5%` | pass (`+1.60%` on `1 968–1 986 m`) |
| Crest gill deck `|grade| <= 3.5%` | pass (`+0.40%` on `6 920–6 964 m`) |
| Crest breather `|grade| <= 3%` for `>= 80 m` | pass (`6 768–7 923 m`) |
| Hairpin apex gentler than approach | pass (`+4.60%` vs `+7.40%`) |
| Descent never enters `R < 55 m` | pass (min descent `R 135 m`) |
| Finish flat starts at `14 196 m`, not `14 016 m` | pass (`14 016 m` is still `−1.20%`) |

Indoor trainers have no brakes. The `−7.80%` pitch is followed by a
`140 m` ease at `−5.00%`. The tunnel sits on `−3.20%`. No descent bend
is tighter than `R 135 m`.

## Power and training curve

Default rider, steady `200 W`, standing start at `0.5 m/s`. Times
below are planning estimates from the elevation knots, not a baked
`./x course-check` simulation.

| Act | Distance | 200 W split | Suggested power |
| --- | --- | --- | --- |
| 1. Ferry launch | `0–980 m` | `2.11 min` | `220–280 W` through the sprint, then settle to `200 W` |
| 2. Fjord shelf traverse | `980–3 623 m` | `9.95 min` | `190–210 W` seated tempo |
| 3. Shelf Stair | `3 623–6 246 m` | `12.77 min` | `200–230 W` sustained; `240 W` on the `+7.40%` pitches if fresh |
| 4. High shelf crest | `6 246–8 227 m` | `4.22 min` | `160–180 W` recover, keep cadence |
| 5. Fast shelf descent | `8 227–12 686 m` | `4.39 min` | `80–140 W`; keep the legs turning; the trainer will not brake |
| 6. Quay return | `12 686–14 416 m` | `2.25 min` | `180–240 W` into the finish sprint |
| **Lap** | **`14 416 m`** | **`35.68 min`** | **tempo climb, fast shelf release** |

200 W speeds on this profile sit near `34 km/h` on the quay, `16 km/h`
on the shelf contour, `12 km/h` on the `+7.40%` stair, and `65 km/h`
on the descent. Time with grade above `+1%` is about `25.6 min`. The
Shelf Stair is the threshold block: about `12.77 min` at `200 W`,
`11.70 min` at `220 W`, `14.08 min` at `180 W`.

One lap at the suggested powers is a compact indoor climb session. Two
laps is a long tempo day. Hold the stair; do not spike the balconies.

## Named segments

| Id | Name | Kind | Span | Category |
| --- | --- | --- | --- | --- |
| `ferry_quay_sprint` | Ferry Quay Sprint | sprint | `80–360 m` | — |
| `shelf_stair` | Shelf Stair | climb | `3 623–7 188 m` | Cat 2 |
| `quay_return_sprint` | Quay Return Sprint | sprint | `14 120–14 340 m` | — |

The east-shelf traverse stays unnamed as a climb: it is a rising
contour approach, not the scored ascent. The descent stays unnamed:
`named_segments` kinds are `climb` and `sprint`.

## Zones

Cover the lap with no gaps and no overlap. Default furniture `none`.
Brief `quay-wall` on the ferry waterfront. Brief `town-lamps` in the
ferry street. Brief `parapet` on the high-shelf balcony. `cut_side` is
the inland / uphill side; fjord water stays on the open side.

| id | start_m | end_m | enclosure | cut_side | scatter_density | crowds | furniture |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `ferry_launch` | 0.0 | 420.0 | `village-lane` | `none` | 0.55 | `high` | `town-lamps` |
| `ferry_quay` | 420.0 | 670.0 | `open-left` | `right` | 0.70 | `normal` | `quay-wall` |
| `ferry_quay_open` | 670.0 | 980.0 | `open-left` | `right` | 0.80 | `normal` | `none` |
| `east_shelf` | 980.0 | 3 623.0 | `open-left` | `right` | 0.90 | `low` | `none` |
| `stair_lower` | 3 623.0 | 3 937.4 | `open-left` | `right` | 0.70 | `low` | `none` |
| `stair_hairpin` | 3 937.4 | 4 272.5 | `open-left` | `right` | 0.55 | `low` | `none` |
| `stair_upper` | 4 272.5 | 6 246.5 | `open-left` | `right` | 0.65 | `low` | `none` |
| `crest_lead` | 6 246.5 | 6 767.7 | `open-left` | `right` | 0.50 | `low` | `none` |
| `crest_rim` | 6 767.7 | 6 964.0 | `open-left` | `right` | 0.40 | `normal` | `none` |
| `crest_overlook` | 6 964.0 | 7 188.0 | `open-left` | `right` | 0.40 | `normal` | `parapet` |
| `crest_runout` | 7 188.0 | 7 923.3 | `open-left` | `right` | 0.45 | `low` | `none` |
| `west_descent` | 7 923.3 | 8 892.7 | `open-left` | `right` | 0.60 | `low` | `none` |
| `headland_tunnel` | 8 892.7 | 9 164.1 | `canyon-cut` | `both` | 0.35 | `none` | `none` |
| `west_wall` | 9 164.1 | 12 685.5 | `open-left` | `right` | 0.70 | `low` | `none` |
| `south_quay` | 12 685.5 | 14 016.0 | `open-left` | `right` | 0.75 | `normal` | `none` |
| `ferry_finish` | 14 016.0 | 14 415.967 | `village-lane` | `none` | 0.50 | `high` | `town-lamps` |

`quay-wall` stays brief: `420–670 m` (`250 m`) on the launch quay.
The cliff `parapet` is the `crest_overlook` span only: `6 964–7 188 m`
(`224 m`). The crest breather `6 768–7 923 m` stays; the rim and
runout keep `furniture: none`. `town-lamps` stay on the two
`village-lane` ferry spans.

## Landmarks

Pins use existing reuse ids and the planned kit ids below.
`./x course-check --strict` needs those kits on disk before a flagship
pass; the generator can still copy the table now. One hero per act
sits in the forward cone.

| id | distance_m | side | road_m | footprint_m | parallel_to_road | Role |
| --- | --- | --- | --- | --- | --- | --- |
| `harbour_light` | 40.0 | `vista` | 0.0 | 8.0 | false | Act 1 weenie on the far quay |
| `ferry_village` | 90.0 | `right` | 16.0 | 28.0 | false | Act 1 ferry hero, inland of the quay |
| `bunting` | 160.0 | `span` | 0.0 | 8.0 | false | Ferry colour over the sprint |
| `bridge` | 203.0 | `span` | 0.0 | 10.0 | false | Brook deck; crossing also authored below |
| `sign` | 520.0 | `right` | 12.0 | 4.0 | false | Quay milestone |
| `fjord_boathouse` | 640.0 | `left` | 22.0 | 18.0 | false | Quay boathouse, water side, on the brief quay-wall |
| `fjord_stacks` | 1 480.0 | `left` | 36.0 | 16.0 | false | Basin stacks, water side |
| `sign` | 1 977.0 | `right` | 12.0 | 4.0 | false | Beck milestone |
| `fjord_stacks` | 2 680.0 | `left` | 34.0 | 16.0 | false | Second stack group |
| `turf_hamlet` | 4 860.0 | `right` | 24.0 | 20.0 | false | Act 3 balcony hamlet, inland |
| `harbour_light` | 5 200.0 | `vista` | 0.0 | 8.0 | false | Climb weenie |
| `turf_bothy` | 7 120.0 | `right` | 22.0 | 12.0 | false | Act 4 crest hero, inland of the overlook parapet |
| `sign` | 7 140.0 | `right` | 12.0 | 4.0 | false | Crest milestone on the overlook |
| `fjord_stacks` | 8 640.0 | `left` | 32.0 | 16.0 | false | Act 5 descent stacks |
| `turf_hamlet` | 11 200.0 | `right` | 22.0 | 18.0 | false | Lower west-wall hamlet |
| `ferry_village` | 13 420.0 | `right` | 16.0 | 26.0 | false | Act 6 return hero |
| `sign` | 14 080.0 | `right` | 12.0 | 4.0 | false | Finish milestone |

`turf_bothy` at `7 120 m` sits within `120 m` of the `7 188 m` crest
and satisfies climb-crest payoff together with the breather.

Reuse pins: `sign`, `bunting`, `bridge`. New kit pins: `ferry_village`,
`fjord_boathouse`, `turf_hamlet`, `turf_bothy`, `harbour_light`,
`fjord_stacks`.

## Crossings

Three decks. Each deck sits on a straight PLAN step.

| Field | Ferry brook | Shelf beck | Crest gill |
| --- | --- | --- | --- |
| `start_m` | `196.0` | `1 968.0` | `6 920.0` |
| `length_m` | `14.0` | `18.0` | `44.0` |
| `drop_m` | `2.4` | `8.5` | `18.0` |
| `style` | `stone-arch` | `stone-arch` | `viaduct` |
| `surface` | `wooden-boards` | `smooth` | `smooth` |
| PLAN step | `1` (`420 m` line) | `13` (`210 m` line) | `55` (`420 m` line) |
| Deck grade | `0.00%` | `+1.60%` | `+0.40%` |

No grade-separated Figure-8 crossing. The rock tunnel is a gallery,
not a crossing.

## Rivers

All three streams run downhill only and join the fjord table. Do
**not** author a wide fjord river parallel to the shelf.

### `ferry_brook`

`width_m`: `6.5`. `depth_m`: `1.4`. Source inland east of the quay,
crosses under the deck at `(0, 203)`, continues west until it joins
`water_table_y`.

| x | z | water_y |
| --- | --- | --- |
| 180.0 | 203.0 | 4.80 |
| 80.0 | 203.0 | 2.40 |
| 0.0 | 203.0 | 0.40 |
| −40.0 | 203.0 | −0.80 |
| −90.0 | 203.0 | −2.20 |

Join at `water_table_y` is a valid end. `water_y` never increases.

### `shelf_beck`

`width_m`: `5.5`. `depth_m`: `1.3`. Source on the east cliff, crosses
the shelf deck at `(346.40, 1 908.25)`, joins the fjord.

| x | z | water_y |
| --- | --- | --- |
| 520.0 | 1 908.3 | 62.00 |
| 466.4 | 1 908.3 | 48.00 |
| 400.0 | 1 908.3 | 36.00 |
| 346.4 | 1 908.3 | 28.00 |
| 300.0 | 1 908.3 | 16.00 |
| 266.4 | 1 908.3 | 4.00 |
| 220.0 | 1 908.3 | −2.20 |

The beck road sits near elevation `50 m`. The channel stays below
adjacent ground and never climbs.

### `crest_gill`

`width_m`: `7.0`. `depth_m`: `1.8`. Source north of the crest rim,
crosses under the viaduct at `(1 000.49, 4 005.69)`, falls south into
the fjord.

| x | z | water_y |
| --- | --- | --- |
| 1 000.5 | 4 220.0 | 340.00 |
| 1 000.5 | 4 145.7 | 280.00 |
| 1 000.5 | 4 080.0 | 200.00 |
| 1 000.5 | 4 005.7 | 160.00 |
| 1 000.5 | 3 960.0 | 80.00 |
| 1 000.5 | 3 905.7 | 20.00 |
| 1 000.5 | 3 820.0 | −2.20 |

The crest road sits near elevation `317 m`. The gill stays below the
deck and never climbs.

## Cliffs, galleries, surfaces, branch roads

**Gallery:** one `rock-tunnel`.

| Field | Value |
| --- | --- |
| `start_m` | `8 973.0` |
| `length_m` | `80.0` |
| `kind` | `rock-tunnel` |
| `open_side` | `right` (ignored for `rock-tunnel`) |
| PLAN step | `69` (`210 m` line) |
| Grade | `−3.20%` |

Reuse `pp_rock_tunnel_portal` and `pp_rock_tunnel_bay`. This is a
descent compression through a cliff spur, not a Millbrook underpass
and not a snow avalanche gallery. `pp_avalanche_gallery_bay` stays off
this course.

**Surfaces:** none beyond the ferry-brook deck. The lap is smooth
asphalt. The brook surface is `wooden-boards` on the crossing entry.

**Branch roads:**

| label | at_m | pose | side | angle_deg | length_m | width_m | surface | grade_pct | closed_gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ferry Holding Lane | `280.0` | `(0.00, 280.00)`, heading `1.570796` | `right` | `68.0` | `48.0` | `4.2` | `smooth` | `0.4` | `false` |
| Boathouse Slip | `640.0` | `(56.43, 631.69)`, heading `1.256637` | `left` | `72.0` | `36.0` | `3.8` | `gravel` | `−1.2` | `false` |
| Upper Shelf Track — Weather Closed | `5 480.0` | `(1 393.14, 2 923.97)`, heading `0.824846` | `right` | `64.0` | `70.0` | `4.4` | `gravel` | `6.0` | `true` |

Keep every spur ribbon outside the `2.25 m` carriageway.

**Cliffs:** designed faces on the cut side. On the east shelf, stair,
crest, and west wall, water is left and the cut is right.

| start_m | length_m | side | toe_m | crest_m | crest_height_m | slope_limit | fade_m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 100.0 | 2 400.0 | `right` | 7.2 | 9.6 | 22.0 | 20.0 | 36.0 |
| 3 623.0 | 2 620.0 | `right` | 7.2 | 10.2 | 28.0 | 20.0 | 36.0 |
| 6 246.5 | 1 680.0 | `right` | 7.2 | 9.8 | 24.0 | 20.0 | 36.0 |
| 8 412.0 | 4 200.0 | `right` | 7.2 | 10.0 | 26.0 | 20.0 | 36.0 |

`toe_m` stays outside the paved edge. Water-side shoulders stay open.

## Kit composition

Each NEW kit lists planned mesh ids and layout. Author one mesh per
later one-model-per-pass mesh author.

| Kit id | Layout | Mesh ids |
| --- | --- | --- |
| `ferry_village` | `straight` | `pp_turf_house_a`, `pp_turf_house_b`, `pp_ferry_pier`, `pp_ferry_boat`, `pp_quay_wall` |
| `fjord_boathouse` | `roadside` | `pp_boathouse`, `pp_ferry_pier`, `pp_spruce_2` |
| `turf_hamlet` | `roadside` | `pp_turf_house_a`, `pp_turf_house_b`, `pp_spruce_1`, `pp_spruce_3` |
| `turf_bothy` | `crest` | `pp_turf_bothy`, `pp_spruce_2`, `pp_cliff_fjord_a` |
| `harbour_light` | `straight` | `pp_harbour_light`, `pp_cliff_fjord_b` |
| `fjord_stacks` | `bend` | `pp_fjord_stack_a`, `pp_fjord_stack_b`, `pp_cliff_fjord_a` |

Scatter and horizon meshes that are not kit pins: `pp_spruce_1`,
`pp_spruce_2`, `pp_spruce_3`, `pp_forest_clump_spruce_a`,
`pp_cliff_fjord_b`, `pp_massif_fjord_wall`, `pp_fjord_hero_wall`.

## Water

The fjord is one flat water plane: `water_table_y: -2.20`. The quay
road at `0.00 m` sits `2.20 m` above that plane. Shelf shoulders, cliff
toes, and the village stay above `water_table_y + 0.45 m` except in
the three stream channels. The shore is a steep rock lip, not a sand
beach.

**Engine gap (planning):** shipped `water_table_y` floods a valley
basin (Millbrook lake, Redrock oasis). A fjord needs the plane on the
water side of the cliff road without drowning inland hollows or the
shelf carriageway. That world slice lands before generator work. Until
then, keep inland relief above the table except in the three stream
cuts. The PLAN, pins, and stream waypoints above do not wait on that
slice.

Terrestrial scatter and turf houses stay above `water_table_y + 0.45 m`.
Boats, quay walls, ferry piles, and reeds at beck mouths may sit at the
waterline.

## Models and kits

Reuse only what still reads as a cold fjord. Do not pin
`alpine_resort_village`, `pass_summit`, `gondola_terminal`, `hay_barn`,
`alpine_chapel`, desert `cactus` / adobe, `oasis_palms`, jungle stilt
kits, Lonely Road abandoned farmsteads, or Tidewater beach huts.

**Reuse candidates** (existing kits / meshes):

| Id | Use |
| --- | --- |
| `pp_rock_tunnel_portal`, `pp_rock_tunnel_bay` | Headland bore |
| `pp_cliff_granite_a` / `b` / `c` | Temporary cliff crease until a fjord crease ships |
| `pp_bridge`, `pp_viaduct` | Brook, beck, crest gill |
| `pp_quay_wall` | Brief ferry furniture |
| `pp_dock_boat` | Quay waterline, if the lake boat still reads |
| `pp_reeds` | Beck mouths only |
| `pp_street_lamp` | Ferry street |
| `pp_finish_arch`, `pp_segment_arch` | Start/finish and named segments |
| `pp_rock_*` granite / basalt | Shore and cut talus |
| `sign` | Quay and crest milestones |
| `bridge` | Crossing composer |
| `bunting` | Ferry start colour |

**Do not reuse as identity:** `pp_pine_*` as the coastal tree,
`pp_willow_*` as the quay shade tree, `pp_hut` as the turf bothy,
`pp_house_1` / `pp_house_2` slate chalets, `pp_church` alpine spire,
`pp_mount_penguin`, snow fences, ski benches, palms, sand, jungle
canopy, sandstone desert cliffs.

**NEW fjord meshes** (one model, one later one-model-per-pass mesh
author):

| Mesh id | Role |
| --- | --- |
| `pp_boathouse` | Ferry-village boathouse on the quay |
| `pp_ferry_pier` | Timber ferry pier and piles |
| `pp_ferry_boat` | Working ferry hull at the pier |
| `pp_turf_house_a` | Turf-roof cottage |
| `pp_turf_house_b` | Second turf-roof cottage |
| `pp_turf_bothy` | High-shelf bothy on the crest |
| `pp_spruce_1` | Dark coastal spruce |
| `pp_spruce_2` | Second spruce silhouette |
| `pp_spruce_3` | Third spruce silhouette |
| `pp_forest_clump_spruce_a` | Distant spruce clump |
| `pp_fjord_stack_a` | Cold fjord sea stack |
| `pp_fjord_stack_b` | Second fjord stack |
| `pp_harbour_light` | Quay light, start weenie |
| `pp_cliff_fjord_a` | Wet slate cliff crease |
| `pp_cliff_fjord_b` | Second fjord cliff crease |
| `pp_massif_fjord_wall` | Far-shore fjord wall |
| `pp_fjord_hero_wall` | Horizon hero wall across the water |

**NEW kits:** `ferry_village`, `fjord_boathouse`, `turf_hamlet`,
`turf_bothy`, `harbour_light`, `fjord_stacks`. Landmark pins in this
file already use those ids.

Horizon hero on this course is the far fjord wall, staged in the start
forward cone. Sea stacks sit in the basin. The harbour light is a
course landmark, not a mountain.

## New theme, ground, horizon, audio, climate

There is no fjord theme today. Shipped stems are `alpine`, `desert`,
`farmland`, and `jungle`. Tidewater Headland plans a separate `coast`
stem for sand and tide. Fjord Shelf needs `godot/themes/fjord.json`.

| Theme field | Planning target |
| --- | --- |
| Stem | `fjord` |
| `ground_style` | `fjord_turf` (new) |
| `climate` | `temperate` with `cold_above_m: 0` so quay crowds wear the cold wardrobe; `snow_becomes_dust: false` |
| `horizon.kind` | `fjord` (new). Shipped kinds are `amphitheatre`, `mesa_volcano`, `ridge`, and `none` |
| `horizon.hero_id` | `pp_fjord_hero_wall` |
| `lint.max_straight_m` | `950` (mountain-road cap; the shelf hugs the wall) |
| Water `deep_color` / `bank_color` | cold fjord steel / wet slate bank, from the draft palette below |
| Dock / shore | `pp_spruce_2` as quay shade; `pp_reeds` at beck mouths only |
| `relief.snow_line_m` | `720` so the `318 m` crest stays turf and rock; snow only on distant far-wall tops |
| Scatter altitude | roadside bands must cover ride elevations `0–318 m` |

**Draft travel-poster fjord palette.** Hex values are draft and need a
later [art-direction.md](../art-direction.md) lock. They are not
theme JSON yet. Alpine morning hexes stay the comparison baseline, not
the target.

| Role | Hex (draft) | Use |
| --- | --- | --- |
| Sky zenith | `#2A5470` | Upper cold-coast sky |
| Sky horizon | `#A8BCC6` | Pale fjord horizon |
| Distant wall haze | `#6E8796` | Far shore veil |
| Fjord deep | `#1A4A5C` | Basin water |
| Fjord shallow | `#3A6A72` | Quay shallows, wet rock edge |
| Wet slate | `#4E5960` | Cliff toe, quay rock |
| Cold turf | `#4A6238` | Shelf grass |
| Dark spruce | `#1E3D32` | Spruce mass |
| Turf roof | `#5A6B3A` | Cottage roofs |
| Tar timber | `#3E342C` | Boathouse, pier |
| Harbour light | `#D9E2E8` | Lamp shaft |
| Cool shadow tint | `#243848` | Cliff shade, wet rock |

Scatter targets: dark spruce on the cut slope, cold turf and moss on
the shelf, wet slate and fjord cliff creases on the wall, sea stacks in
the basin. No wheat, no saguaro, no kapok, no marram dune grass, no
alpine wildflower meadow as the identity verge.

Audio gaps: no fjord bed ships today. Farmland still points at alpine
stems. Unknown `audio.ambience` ids currently take the alpine cowbell
profile ([sound.md](../sound.md)). Planning ids: `audio.ambience`
`fjord`, `wind_loop` `fjord-gale`, `extra_loop` `fjord-gulls`. Cowbell
stays off. `stream.ogg` still follows authored becks and crossings. A
fjord-wash loop keyed to distance from the water table is optional
later work.

Climate and crowds: cold coastal kit from the quay. Alpine
`cold_above_m: 180` would leave the ferry village in temperate clothes.
`CrowdClimate::for_climate_and_elevation` already turns cold at or
above `cold_above_m`, so `0` is enough without a new climate base.

Atmosphere: clear cold day, heavier sea haze than alpine valley fog,
wind stronger on the high shelf. Rain is a later weather pass. Golden
hour can wait for the art-direction lock.

`scatter-altitude` fails when a ride elevation sits outside every
roadside band. Fjord scatter must cover `0–318 m` on the shelf, stair,
and crest.

## Design-rule checklist

Planning targets against [course-design.md](../course-design.md). The
generator still has to prove them with `./x course-check --strict`.

| Rule | Plan |
| --- | --- |
| Cyclist-first 200 W time | `35.68 min` lap; stair `12.77 min`; beats `45–90 s` |
| Terrain-coherent routing | Ferry quay, fjord shelf, cliff stair, high rim, west wall |
| Compression → release | Ferry lane, cliff cut, balcony, tunnel, crest, quay return |
| Weenies and earned height | Far wall and harbour light in the start cone; stair overlooks the lower shelf |
| Distinct roster identity | Fjord-wall ring + shelf-stair climb + ferry-first acts |
| Mixed turns | `38.78%` minority share; right fjord bowls plus left restore turns |
| Straight diversity | Longest `820.0 m`; `CV 0.800` |
| No switchback comb | One eased stair hairpin, then a balcony |
| Corner easements | `72 m` hairpin flanked by `150 m` arcs |
| Hairpin breathers | Apex `+4.60%` versus `+7.40%` approach |
| Safe descents | Floor `−7.80%`; min descent `R 135 m` |
| Varied climb signature | Staircase with balcony breathers, not one constant ramp |
| Crossing decks | Three decks on straights, `|grade| <= 3.5%` |
| Start / finish flat | `>= 150 m` of `|grade| <= 0.5%` straddling `0` (`14 196–220 m`) |
| Crest payoff | `1 155 m` breather on the high shelf |
| Plan clearance | `101.8 m`; no Figure-8 pinch |
| Open outsides | Fjord kept open on exposed coastal bends |
| Furniture restraint | Default `none`; quay-wall `420–670 m`; parapet `6 964–7 188 m` |
| Water downhill | Fjord table plus three streams that only fall |
| Scatter altitude | Bands cover `0–318 m` ride elevation |
| Review gate | Geometry is specified; theme, kits, and fjord-table slice still land before a strict pass |

## Implementation order (later)

This file does not start that work. When a later session implements
the course, the order is:

1. World slice for a fjord water table on the seaward side of a cliff
   road, plus a `fjord` horizon kind.
2. Theme `fjord`, `fjord_turf` ground, palette lock, audio stems,
   `cold_above_m: 0`.
3. New meshes and kits, one model per later one-model-per-pass mesh
   author.
4. Generator under `courses/fjord_shelf/`, then
   `godot/routes/fjord_shelf/route.json`.
5. `./x course-check --strict`, review sheets, `./x course-shots`,
   helicopter frames at every crossing, tunnel portals from outside and
   inside, and a [course.md](../course.md) row.

A missing engine primitive needs that engine slice before course-pack
Rust edits ([course-isolation.md](../course-isolation.md) C9).

## Out of scope

Do not implement. This planning file does not add a generator, route
JSON, theme, kit, mesh, shader, or catalog row. It does not edit
[course.md](../course.md), [art-direction.md](../art-direction.md),
[tidewater-headland.md](tidewater-headland.md), or any other doc. It
does not register `fjord_shelf` in the picker. It does not redesign
Penguin Pass, Millbrook Crossing, or Tidewater Headland. Sand, dunes,
beach huts, a lighthouse crest, a snow col, a Swiss resort start, and
a Figure-8 underpass stay off this road.
