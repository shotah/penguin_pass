# Course and bike physics

`pp-course` is the road and the longitudinal bike model. It does not
link Godot or Bluetooth. The Godot extension samples the centerline to
build the mesh and calls `Ride::step` each frame.

Built-in course notes and plans for new loops live under
[`docs/courses/`](courses/). The jungle biome kit write-up is
[`courses/jungle-kit.md`](courses/jungle-kit.md). For how a route becomes a
world, start with [world-pipeline.md](world-pipeline.md).

## Penguin Pass

Flagship 16.5 km high-density alpine grand tour loop ([course-design.md](course-design.md)),
generated reproducibly by `courses/penguin_pass/generate.rs`
(with modular helpers under `courses/penguin_pass/{elevation,zones,features,landmarks,branches}.rs`).
The start line sits in the bilateral Swiss alpine resort village on a crisp flat
sprint straight (`370 m` wrapped start/finish), heading west toward Mount Penguin
across the wooden creek bridge over a real alpine creek (`village_creek`).
Flowing green meadow S-bends past a Swiss hay barn lead into a winding pine
forest gorge climb, a panoramic mid-climb balcony and stone viaduct breather,
an upper stacked pass ascent with two varied compound-eased signature hairpins
(`165 → 68 → 165 m` and `185 → 74 → 185 m`; brief single-sided `pass-bollards`
along the open valley edges), a cliffside chapel, gondola
terminal, high snowline transition (`snow-fence` / `snow-poles`), a `72 m`
avalanche gallery facing the sunlit valley vista, a high snow-zone stone
viaduct, and a `10.9%` summit kick to the snowy **Col du Pingouin** saddle near
`642 m`. From the curved high-alpine snow ridge (obelisk plaza, winter-closed
glacier spur, alpine refuge hut), a fast carving canyon descent plunges through
a `64 m` carved stone rock tunnel, an eased canyon horseshoe (brief single-sided
`timber-rail` on the forest gorge ledge and the post-tunnel canyon drop), a gorge stone
viaduct, and sweeping valley meadows back to the bilateral resort finish
straight. The route authors dense 6-act compression → release `zones`, 15
pinned alpine `landmarks` (keeping `village` and `hut` pinned alongside the
showcase resort, chapel, gondola, hay barn, and summit obelisk beats), 7 fake
connecting `branch_roads`, 1 world-length alpine creek `rivers` channel, 2 overhead
`galleries`, 1 designed `cliffs` face on the `cliff-cut-traverse`, and 3
`named_segments` (`Village Creek Sprint`, `Forest Gorge Climb`, and
`Col du Pingouin`), passing `./x course-check --strict` with zero
errors and zero warnings.

| | |
| --- | --- |
| Lap length | 16 501.2 m along the 3D centerline |
| Total ascent | 646.8 m (equals the descent) |
| Named segments | `Village Creek Sprint` (0–300 m); `Forest Gorge Climb` (1 031–3 387 m, Cat 2); `Col du Pingouin` (3 959–8 357 m, Cat 1) |
| Elevation | 0 m at the line, crest 641.5 m at 8 356 m (well above the 580 m snowline) |
| Grade | −9.75% to +10.90%, sampled every 1 m |
| Steepest grade change | 0.25 percentage points per meter |
| Minimum horizontal radius | 68.0 m (two varied compound-eased pass hairpins at 68 m and 74 m flanked by 165–185 m entry/exit arcs; sweeping curves 88–260 m) |
| Turn balance | 41.6% minority turn share (897.0° L / 1 257.0° R) |
| Longest straight | 370.0 m (wrapped village start/finish straight; CV 0.34) |
| Minimum plan clearance | 151.8 m linter clearance (162.3 m ignoring stretches within 220 m; 225.1 m between distinct road legs >400 m along centerline) |
| Footprint | 4 531.9 m east-west by 3 989.3 m north-south, centered on the origin |
| Crossings | Wooden creek bridge at 120 m (over `village_creek`); three 44 m stone viaducts at 3 689.5 m, 7 637.2 m, and 12 934.4 m |
| Galleries | 72 m avalanche gallery at 7 930.0 m (`open_side: "left"`); 64 m rock tunnel at 11 075.0 m |
| Branch roads | 7 fake connecting spurs (Village Side Street, Meadow Farm Lane, Forest Valley Fork, Lift Access — Winter Closed, Glacier Road — Winter Closed, East Side-Valley Road, Village Bypass) |

Acts along the lap: bilateral resort village, wooden creek bridge over
`village_creek`, sprint, and flowing meadow S-bends (~0–1.1 km), winding pine
forest gorge (~1.1–3.4 km), mid-climb Viaduct 1 balcony breather (~3.4–4.0 km
at 2.3%), stacked upper pass ascent with two varied compound-eased hairpins,
cliffside chapel, gondola terminal, snowline transition, 72 m avalanche gallery,
Viaduct 2 shelf (2.6%), and 10.9% summit kick (~4.0–8.35 km), snowy curved
**Col du Pingouin** summit ridge (~8.35–9.35 km, ≥180 m saddle breather and
gentle `|grade| ≤ 3.4%` snow swells with pass obelisk plaza and refuge hut),
fast carving canyon descent (~9.35–15.3 km with 64 m rock tunnel, eased canyon
horseshoe, Viaduct 3 shelf at −2.21%, and lower-canyon S-loop), and the valley
meadow sweep into the bilateral village finish straight (~15.3–16.5 km). A
default rider at a steady 200 W takes about 56.4 minutes for the lap (about 46.4
minutes climbing), with a longest dead stretch of 86.3 s.

Distance below is meters along the 3D centerline. Ride elevation and
grade come from that stored centreline. Elevation is meters above the
start line. Grade is percent, positive uphill.

```text
3D m   grade
   0   .......... bilateral resort village, creek bridge & sprint
 500   ##........ flowing meadow S-bends & hay barn
1100   ######.... winding pine forest gorge climb
3400   ##........ mid-climb balcony breather & viaduct 1
4000   #########. stacked pass climb, hairpins, chapel & gondola
7000   #########. snowline granite cut & pass shelf
7640   ###....... high snow viaduct 2 balcony
7750   ########## 10.9% summit kick
7930   ###....... 72 m avalanche gallery
8350   ###....... snowy Col du Pingouin saddle & summit ridge
9400   ########## fast carving canyon descent & 64 m rock tunnel
12150  #######... canyon horseshoe overlook
12935  ##........ gorge viaduct 3 shelf
13100  #########. lower canyon sweepers & S-loop
15300  ########.. valley meadow return & hay barn
16400  .......... bilateral resort village finish straight
```

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0 | 0.00 | 0.00 |
| 120 | 0.00 | 0.00 |
| 1 000 | 9.44 | 1.80 |
| 2 000 | 68.11 | 6.20 |
| 3 000 | 153.42 | 9.10 |
| 3 700 | 197.56 | 2.30 |
| 5 000 | 304.97 | 10.90 |
| 6 000 | 410.48 | 6.40 |
| 7 000 | 511.90 | 10.90 |
| 7 650 | 576.74 | 2.60 |
| 8 356 | 641.53 | 0.00 |
| 9 000 | 635.37 | −3.40 |
| 10 000 | 568.20 | −9.65 |
| 11 100 | 462.00 | −9.75 |
| 12 500 | 336.35 | −6.64 |
| 12 950 | 309.84 | −2.21 |
| 14 500 | 168.76 | −9.65 |
| 16 000 | 31.33 | −8.65 |
| 16 501 | 0.00 | 0.00 |

## Millbrook Crossing

Built-in 6.0 km grade-separated alpine Figure-8 town and lake circuit
(`theme: "alpine"`, `mood: "energetic"`, `bots: true`), generated reproducibly by
`courses/millbrook_crossing/generate.rs` (with modular zone
builders under `courses/millbrook_crossing/{lake,mountain,countryside,cityscape}.rs`).
The two-lobe Figure-8 closure (`6 001.4 m`, `71.0 m` ascent, exact `50.0%` L/R turn
balance `443° L / 443° R`) features a `72 m` cut-stone `rock-tunnel` underpass at
`y = +1.50 m` crossed at `85°` directly overhead by the descending upper ridge road
at `y = +16.00 m` (`Δy = 14.50 m`) on real terrain. The town precinct
(`5599–6001.4 m` / `0–482 m`) is a continuous walled Old Town of curve-following
`old_town_*` street kits (see [millbrook-old-town.md](courses/millbrook-old-town.md)):
three `village-lane` zones with `"furniture": "paved-street"` and high crowds, warm
`brick-road` on the finish sprint corridor and from Market Square to the countryside,
and gentler `cobblestones-soft` on the launch curve through `305 m`. Spanning
`old_town_gate` pairs bookend the precinct; overhead `bunting` marks Guild Street,
the return bend, and Bakers' Curve; the riverside `town_church` spire past Bridge #3
is the only non–Old-Town town landmark. Six other road `surfaces` cover smooth
asphalt, gravel, packed dirt, and concrete plates outside the precinct; `quay-wall`
still frames the waterfront. A flat alpine valley lake (`water_table_y: -2.40`) is
fed by three world-length inlet/outlet `rivers` (`mill_outlet`, `north_inlet`,
`west_outlet`) that cross the bridges and continue until they leave rider sight,
join the lake, or reach the world edge, with three styled `crossings`
(`stone-arch`, `covered-wood`, `iron-truss`), lakeside and countryside `landmarks`,
and three `named_segments` (Towpath Gravel Sector sprint, Millbrook Koppenberg Cat 4
climb, Waterfront Sprint). Roadside walls and fences are brief single-sided accents
at the watermill crossing and the over-tunnel overpass; most open and forest zones
keep `furniture: none`, matching [course-design.md](course-design.md) *Roadside
furniture restraint*. Passes `./x course-check --strict` with zero errors and zero
warnings.

## Redrock Caldera

Built-in 9.50 km grade-separated desert Figure-8 oasis circuit
(`theme: "desert"`, `mood: "energetic"`, `bots: true`), generated reproducibly by
`courses/redrock_caldera/generate.rs` (with modular zone builders
under `courses/redrock_caldera/{oasis,town,badlands,canyon}.rs`).
The two-lobe Figure-8 closure (`9.50 km`, `183 m` ascent, exact `50.0%` L/R turn
balance, `23:00` at 200 W) features a turquoise oasis lagoon on a flat desert
water table, **Arroyo Oasis** adobe town (`adobe_row`, `adobe_square`,
`mission_church`), a road-spanning natural **`pp_sandstone_arch`**, a red-dirt
badlands mining sector, a `76 m` cut-stone `rock-tunnel` underpass crossed at
`85.0°` directly overhead by the mesa road (`Δy = 20.5 m`), the **El Mirador** Cat 3
climb to a *Firewatch*-style **`lookout_tower`** crest, three styled bridge
crossings over world-length oasis rivers and a canyon wash, and three `named_segments`
(Badlands Gravel Sector sprint, El Mirador Cat 3 climb, Oasis Promenade Sprint).
Oasis `town-lamps` and `quay-wall` remain; brief single-sided `stone-wall` and
`parapet` accents mark the oasis-east crossing and mesa overpass, while the
summit crest, canyon, badlands, climb, and descent zones keep `furniture: none`,
matching [course-design.md](course-design.md) *Roadside furniture restraint*. Passes
`./x course-check --strict` with zero errors and zero warnings.

## Lonely Road

Built-in 18 km solitary farmland loop (`theme: "farmland"`, `mood: "solitary"`,
`bots: false`, zero crossings), generated reproducibly by
`courses/lonely_road/generate.rs`. Broad left and right
sweeping rural S-bends (`R = 340–520 m`, `30.0%` minority turn share), varied
highway straights (`max 1 654.9 m`, `CV 0.53`), and lyrical prairie swells
(`−2.2%` to `+3.2%`, `125.8 m` total ascent) replace the earlier symmetrical
rectangle. Atmospheric solitary farmland `zones` (`crowds: "none"` throughout,
mixing open wheatfields, sheltered creek windbreaks, and ridge overlooks),
pinned desolate `landmarks` (`abandoned_farmstead`, `abandoned_barn`,
`abandoned_house`, `abandoned_wooden_house`, `abandoned_shed` — each composed from
`pp_abandoned_*` buildings plus weathered fence, wall, and well props), `horizon_bearing_rad`, and two `named_segments`
(`Prairie Flats Sprint` and `Wheatfield Rise`, Cat 4). Wheatfields, meadows,
windbreaks, and overlooks stay `furniture: none`; brief single-sided `wood-fence`
accents sit only beside abandoned farmsteads and homesteads, matching
[course-design.md](course-design.md) *Roadside furniture restraint*. Passes
`./x course-check --strict` with zero errors and zero warnings.

## Welcome to the Jungle

Built-in 12 km tropical karst river-valley ring (`theme: "jungle"`,
`mood: "energetic"`), generated reproducibly by
`courses/welcome_to_the_jungle/generate.rs` (with helpers in
`courses/welcome_to_the_jungle/features.rs`). The lap starts at the
lookout crest and descends first: a flat crest launch, grove descent and
ruin vista into the valley, the stilt village, a river sprint along
`karst_river`, two stone-arch wooden-board decks over a wider
`karst_river`, a canopy ruin arch, a waterfall bend, and the Karst Stair
climb back to the lookout finish. The closed-loop datum is the crest, so
the valley floor sits below the start. Jungle roadside scatter and the
valley ground layers cover that below-crest floor; mossy slope and cliff
moss stay on the high bands. Pinned
jungle kits (`jungle_stilt_village`, `jungle_dock`, `jungle_arch`,
`jungle_waterfall`, `jungle_grove`, `jungle_shrine`, `jungle_lookout`,
`jungle_ruin`) and three `named_segments` (`Grove Descent`,
`Village River Sprint`, `Karst Stair` Cat 3). Lap length is 12 014.2 m with
202.2 m of ascent. Passes `./x course-check --strict` with zero errors
and zero warnings.

## Tuning Loop

Built-in 2 km true-flat farmland loop (`theme: "farmland"`, `mood: "cruising"`,
`bots: false`, `arcade: false`), generated reproducibly by
`courses/tuning_loop/generate.rs`.
The lap holds constant elevation so ride grade stays 0% and HUD km / km/h
can be compared with trainer wheel speed. Real Neo 2T `--trace` rides have
used this loop for speed-and-distance checks ([speed-and-distance.md](speed-and-distance.md)).
The workout picker **FTP test** entry loads this loop with the built-in
Ramp test ([workouts.md](workouts.md)). Mixed left and right farm bends,
varied straights, and a start/finish straight keep the circuit rideable for
standing starts and steady pedalling. Farmland pins (`farmstead`, `barn`,
`windmill`, `hay_barn`, `sign`, `pasture`, `hay_yard`) sit off the corridor.
The fun segment is the `Hay Bale Dash` sprint on the west cruise. Open
fields stay `furniture: none`; a brief single-sided `wood-fence` sits only
beside the barn. Passes `./x course-check --strict` with zero errors and
zero warnings.

| | |
| --- | --- |
| Lap length | 1 999.8 m along the 3D centreline |
| Total ascent | 0.0 m |
| Named segments | `Hay Bale Dash` sprint (905.6–1 181.2 m) |
| Elevation | 0.0 m everywhere |
| Grade | 0.00% along the lap |

## Crater Bore

Built-in 14.55 km volcanic through-cone workout loop (`theme: "volcanic"`,
`mood: "cruising"`, `bots: false`, `arcade: false`), generated reproducibly by
`courses/crater_bore/generate.rs` ([`docs/courses/crater-bore.md`](courses/crater-bore.md)).
The rider launches across a dark cinder-ash plain toward the sculpted horizon
volcano (`pp_volcano_hero` and billowing ash plume), climbs a staircase outer
ash slope (`+6.4%` to `+8.4%` pitches with breathers), enters the `256 m`
West Bore rock tunnel (`+1.60%`), emerges onto a mixed-turn inner crater bench
overlooking the crater lake (`water_table_y: -4.80 m`) and volcano observatory
(`crater_observatory`), exits through the `192 m` East Bore (`−1.80%`), and
descends the far volcanic flank back to the finish arch. Two `11.6 m`
`stone-arch` decks span the crater outlet and inlet rivers, volcanic cliffs
use `pp_crater_rim_rock` creases and triplanar `cliff_basalt` normals, and
pinned landmarks (`cinder_cone`, `cinder_field`, `cinder_blocks`, `crater_rim`,
`rim_cairn`, `crater_observatory`, `sign`) frame three named segments
(`Ash Plain Sprint`, `Ash Slope` Cat 3, `Ash Return Sprint`). Passes
`./x course-check --strict` with zero errors and zero warnings.

| | |
| --- | --- |
| Lap length | 14 553.7 m along the 3D centreline |
| Total ascent | 139.4 m (crest 139.7 m) |
| Grade | −5.80% to +8.40% (mild `+1.60%` / `−1.80%` inside bores) |
| Galleries | 2 (`rock-tunnel`: West Bore `256 m`, East Bore `192 m`) |
| Crossings | 2 (`stone-arch`, `11.6 m` each) |

## Salt Basin

Built-in 19.25 km desert salt-pan tempo loop (`theme: "salt"`,
`mood: "cruising"`, `bots: false`, `arcade: true`), generated reproducibly by
`courses/salt_basin/generate.rs` ([`docs/courses/salt-basin.md`](courses/salt-basin.md)).
The rider launches onto a flat pan-edge straight framed by `desert_watertower`
with the flattened interior dry salt lake (`Field::set_playa_basin`,
`salt_playa` polygonal Voronoi crust shader, and `pp_salt_crust` scatter)
stretching wide on the right and stratified mesas on the horizon. The flat pan
stretches (`0–12 792 m` and the `18 820–19 246 m` finish straight) ride on a
compacted `salt-flat` tire-track road (`road_salt`), transitioning onto
weathered desert asphalt at the Mesa Toe for the `+7.09%` Mesa Shelf climb,
`136.0 m` crest (`ruin` overlook with stone parapet), and sweeping descent.
After an east-shore tempo straight (`desert_windmill`), north-shore S-bends
(`salt_works`, `abandoned_well`, `temple` vista), and pan-edge `playa_cairn`
beats, the road climbs off the pan and sweeps back down to the finish arch.
Passes `./x course-check --strict` (geometry and road occupancy) with zero
errors and zero warnings.

| | |
| --- | --- |
| Lap length | 19 246.5 m along the 3D centreline |
| Total ascent | 153.2 m (crest 136.0 m) |
| Grade | −4.87% to +7.09% |
| Named segments | `Playa Launch Sprint`, `Mesa Shelf` (Cat 3), `Basin Finish Sprint` |

## Harbour Crit

Built-in 6.64 km harbour-town criterium (`theme: "harbour"`,
`mood: "energetic"`, `bots: true`, `arcade: true`), generated reproducibly by
`courses/harbour_crit/generate.rs` ([`docs/courses/harbour-crit.md`](courses/harbour-crit.md)).
The rider launches east along the cobbled Inner Quay (`cobblestones-hard`) with
waterfront shops, a working cargo crane (`harbour_crane`), harbour docks, and a
sheltered harbour basin (`Field::set_harbour_basin`, `water_table_y: -2.20 m`,
`harbour_quay` terrain shader, coastal sea-horizon headlands and isles) gleaming
on the open right side. The circuit hooks onto the East Mole (`harbour_beacon`,
`iron-truss` lock-cut deck over `harbour_cut`), climbs past working warehouses
(`harbour_warehouse`) up the steep cobbled **Harbour Steps** kicker (`+10.4%`,
lined with town lamps, bunting, and cheering crowds) to the `town_church` crest
at `36.96 m`, drops eased into Old Town cobbles and brick (`town_square`,
`shop_row`, `R 62 m` right-hander), passes the covered `fish_market` hall on
Fish Quay, and sprints along the Outer Quay back to a flat Inner Quay finish.
Passes `./x course-check --strict` (geometry and road occupancy) with zero
errors and zero warnings.

| | |
| --- | --- |
| Lap length | 6 642.9 m along the 3D centreline |
| Total ascent | 58.0 m (crest 36.96 m) |
| Grade | −6.80% to +10.40% |
| Crossings | 1 (`iron-truss`, `32.0 m` lock-cut deck) |
| Named segments | `Inner Quay Sprint`, `Harbour Steps` (Cat 4), `Old Town Cobbles`, `Outer Quay Sprint` |

## Coordinates

Meters, right-handed, Y up. A position is `[x, y, z]` with `y` as
elevation. Heading zero points toward +x. A positive arc angle turns
toward +z, which is a **right** turn for the rider. Older text calls `x`
east and `z` north. [coordinates.md](coordinates.md) has a diagram and
lists the maps and labels that are mirrored.

The tangent from `tangent_at` is the direction of travel, already a
unit vector. Point the rider along that vector. Godot's camera forward
is −Z; this course does not use that as its travel direction.

On a closed course, distance arguments wrap with Euclidean remainder,
including negatives and distances past the lap. Set `"closed": false` for
a finite open path: the polyline need not return to the start, and
distance clamps to `[0, length_m]`.

## Data file

`godot/routes/penguin_pass/route.json` is embedded with `include_str!`
and parsed with serde. `Course::penguin_pass` returns that loop. Any
other text goes through `FromStr` (`str::parse` or `Course::from_str`
with the trait in scope). Invalid data is a `CourseError`, not a panic.

## Modular and custom routes

Contributors and authors pairing with an AI assistant start at
[contribute-courses.md](contribute-courses.md).

Built-in handcrafted routes ship as one subfolder per id under
`godot/routes/<id>/route.json` (for example `penguin_pass`,
`millbrook_crossing`, `redrock_caldera`, `lonely_road`, and
`welcome_to_the_jungle`). The checked-in
JSON for each built-in id is produced by `courses/<id>/generate.rs` (and
helpers under `courses/<id>/`). At runtime the Godot extension also scans
`res://routes/` and `user://routes/` for more closed loops.

Custom routes can use either layout:

- Subfolder: `user://routes/<id>/route.json`
- Flat file: `user://routes/<id>.json`

Shipped built-in loops and other JSON routes share `CourseChoice::Custom`
(`json_route(id)`). Settings strings stay the folder ids (`penguin_pass`,
`lonely_road`, `millbrook_crossing`, `redrock_caldera`,
`welcome_to_the_jungle`). A folder under
`godot/routes/<id>/` with a **new** id registers from the Godot scan:
`catalog.builtin` inserts the row by `catalog.order`; other ids append after
the default catalog. `register_routes` skips ids already in that catalog.
Shipped `route.json` files carry the C1 pack fields (`catalog`,
`records_key`, `badge_id`, `layout_seed`). Resolvers use those values, or
generic defaults when a field is omitted. See [course-isolation.md](course-isolation.md)
for how registration and world isolation work.

The route id must be a lowercase slug (`[a-z][a-z0-9_-]*`). On Linux,
Godot maps `user://` to
`~/.local/share/godot/app_userdata/Penguin Pass/routes/`.

Each JSON file may include optional metadata fields on the root object
(alongside `name`, `start`, `segments`, `centerline`, `crossings`, `surfaces`,
`rivers`, `zones`, `landmarks`, `signs`, `named_segments`, `galleries`,
`cliffs`, `branch_roads`, and `music_altitude`):

| Field | Default | Valid values |
| --- | --- | --- |
| `closed` | `true` | `true` for a loop; `false` for a finite open road |
| `kind` | `"road"` | `road` for a paved course, or `trail` for a gravel and dirt bed with no paved road |
| `description` | `""` | Any string (course-picker blurb) |
| `theme` | `"alpine"` | Theme file stem under `godot/themes/` (e.g. `alpine`, `desert`, `farmland`) |
| `mood` | `"energetic"` | `energetic`, `cruising`, or `solitary` (fallback ride-music palette when no zone, segment, or altitude spec applies; see [music.md](music.md)) |
| `bots` | `true` | `true` or `false` — when `false`, the route rides without pacing bots |
| `arcade` | `true` | `true` or `false` — when `false`, the route rides without fish or powerups even when Settings has Fish and powerups on |
| `horizon_bearing_rad` | omitted | Optional finite angle in radians from +X toward +Z for the distant horizon peak |
| `road_wear` | omitted | Optional integer `1..=10` overriding the theme's asphalt sun-baked / wear level (`1` freshly laid, `10` heavily sun-baked & cracked) |
| `water_table_y` | omitted | Optional finite valley water-table elevation (metres); renders one flat subdivided water plane at `y`. Rivers near that height share it; a river more than 2 m above it keeps its own sloped ribbon |
| `trough` | omitted | Optional authored glacial landform in world space: channels, peaks, terraces, glaciers, meadows, and props. It replaces procedural relief, and the road and rivers are cut into it. Heights are metres above `water_table_y`. See [trough.md](trough.md) |
| `catalog` | omitted | Optional object with `builtin` (`true`/`false`) and `order` (integer). When omitted, `builtin` is false and `order` is omitted so the picker appends the row. A built-in sets `builtin` true and `order` so the picker inserts the row. Shipped packs already set these fields. |
| `records_key` | omitted | Optional records key string. When omitted, the key is `route:{id}`. Reverse appends `:rev`. Shipped packs set `route:{id}` explicitly. |
| `badge_id` | omitted | Optional arcade badge course id. When omitted, the badge id is the folder id. Shipped packs set the folder id unless a course needs a distinct badge scope. |
| `layout_seed` | omitted | Optional unsigned integer seed for fish and power-up layout. When omitted, the seed is FNV-1a of the folder id. Shipped packs set their own seeds. |

Invalid JSON, or a **closed** course whose geometry does not close, is
rejected at parse time. The picker skips ids that fail slug validation.

The file is a horizontal path plus a stored 3D centreline. Segment lengths
and arc radii are meters. Arc angles are radians, positive to the right. When
`centerline` is present, each entry is `[x, y, z]` in metres. The bake
samples the smoothed road every `10 m` and keeps a point only when
dropping the span would move the road more than `1.0 m` in 3D, so a flat
or steady straight can be two points far apart.
The ride follows a centripetal Catmull-Rom curve through those points, so
polygon corners round off. Ride elevation is the curve `y`. Ride grade is
derived from that curve over a sliding 20 m horizontal window, so the
number changes as the next points enter the window. Parse stores that
windowed grade on each tessellated vertex, and a ride query interpolates
the neighbouring cached samples. Do not store `grade` on a
route that has a centreline; a stored grade profile drifts away from the
road.

Legacy files without `centerline` still accept `grade`. Omitted or empty
`grade` becomes one flat `hold` at `0.0%` over the horizontal length.
When `grade` is present, spans must sum to the horizontal length, meet at
the same grade on closed loops (no steps), stay within ±100%, and bring
the elevation back to the datum on closed loops. Open courses may step
grade between spans. Penguin Pass itself stays within ±12%.

Built-in generators and the seeded route generator write the stored
`centerline` and omit `grade`.
`./x route-centerline --write <route.json>` (or `--built-in`) can rebake
a centreline from the current 3D road and drop any leftover `grade`.

```json
{
  "name": "Penguin Pass",
  "start": { "x": 0.0, "z": 0.0, "heading_rad": 3.141592653589793 },
  "segments": [
    { "type": "line", "length_m": 246.046 },
    { "type": "arc", "radius_m": 44.288, "angle_rad": -3.141592653589793 }
  ],
  "centerline": [
    [0.0, 0.0, 0.0],
    [-2.0, 0.01, 0.0]
  ]
}
```

Legacy `smooth` eases from the previous grade to `to_grade_pct` with a
smoothstep, so the grade and its slope match the spans on either side.
Legacy `wave` is `amplitude_pct * sin(2π * cycles * s / length)` and must
start from 0%.

`crossings` is an optional array of deck openings (bridges and similar).
[bridges.md](bridges.md) lists lengths, depths, and arch positions.
Each entry has `start_m`, `length_m`, and `drop_m` in 3D centreline metres
(the same measure as `position_at` sampling), plus a `surface` label such as
`wooden-boards` or the other `RoadSurface` kebab names in `pp-core`. Optional
`style` picks the bridge prop (`stone-arch` default, or `viaduct`,
`covered-wood`, `iron-truss`). Distances must stay inside one lap without
wrapping past the start line; spans must not overlap. A crossing does not
change the grade profile. Penguin Pass names four crossings: the valley creek
bridge at 120 m (`wooden-boards`, 11.6 m), and three alpine viaduct decks at
3 689.5 m, 7 637.2 m, and 12 934.4 m (`smooth`, 44 m each, 26 m gorge drop).
Omitted or empty `crossings` is valid. Entries without `style` deserialize as
`stone-arch`. `./x course-check` errors (`crossing-mesh`) when
`length_m` does not match native mesh spans: short `stone-arch` decks tile
from `11.6 m` and `5.8 m` arches at scale `1.0`; taller styles scale
`44 m`, `18 m`, or `32 m` natives within `0.75`–`1.45`. Errors (`river-span`)
when centreline wet intervals over an authored `rivers` channel are not
covered by a touching run of crossings (plus about `0.5 m` of deck past each
wet end when the lap allows).

`rivers` is an optional array of continuous river centerlines for terrain
carving and Godot water surfaces. Each river has a non-empty `id`, positive
`width_m` and `depth_m`, optional non-negative `valley_width_m` (metres,
default `0.0`), and at least two waypoints with finite `x`, `z`, and
`water_y` (metres). [`CourseRiver::closest_sample`] projects a horizontal query
onto the polyline and returns lateral distance, signed offset, interpolated
`water_y`, and a unit flow tangent. [`Course::rivers`] and the polylines
themselves are unchanged by [`Course::reversed`]. Omitted or empty `rivers` is
valid. Course lint marks centreline samples wet when lateral distance to the
nearest river centreline is at most half of `width_m`; every wet interval on
the lap needs a crossing deck (see `river-span` in [`course-design.md`](course-design.md)).
For sloped rivers, `Field` clamps the resolved `water_y` at least
`0.40 m` below adjacent uncut ground so channels stay the lowest point in their
corridor without floating. When `valley_width_m` is `0.0`, `Field::with_rivers`
uses the default narrow bank cut (`5–14 m`); setting `valley_width_m > 0.0`
(for example `40–80 m` on a sloped mountain-valley river) widens bank carving
into a broad, strictly down-carved concave V/U valley envelope from both
hillsides into the riverbed while keeping nearby roadbeds protected. When
optional `water_table_y` is also set
(`Course::water_table_y()`, preserved across [`Course::reversed`]), the valley
shares a single flat water surface at that elevation while `rivers` still carve
the channel bed and banks beneath it (any river sitting above
`water_table_y + 2.0 m` keeps its own sloped ribbon).

**Downhill rule.** Water does not flow uphill. Each river has a high end
(source or lake inlet) and flows only downward; along the polyline, waypoint
and resolved `water_y` must never increase from upstream to downstream. A
`water_table_y` lake is one flat surface: inlet rivers arrive at or above it
and join the lake, outlet rivers leave at or below it and continue down without
climbing the basin. When a watercourse must cross a hill, cut the hill so the
channel stays at or below the upstream water surface; do not let the ribbon
walk up the slope. A culvert or tunnel through the hill is allowed only when
the water exits at or below its entry height. Per-point bank clamping is
necessary but not sufficient: after `Field` pulls each sample under adjacent
ground, the resolved ribbon must still be monotonically non-increasing
downstream.

A river is a **course and world feature**, not a bridge prop. The polyline
must run the natural length of that watercourse through the playable world:
upstream source or lake inlet, the road crossing, and downstream continuation
until the channel leaves the rider's sight or joins a lake, gorge, or world
edge. A stub that starts and ends beside the deck, still visible from the
road, breaks the landscape. A `Crossing` spans a river; it does not create
one. See [course-design.md](course-design.md) and
[course-lessons.md](course-lessons.md).

Crevasses and gorges follow the same rule. A viaduct or high bridge may sit
over a crevasse, but the cut is a landscape feature with its own open and
closed length: it opens where the land splits, runs through the crossing, and
closes or leaves sight on its own course. A notch chopped only under the deck
reads as a pit dug for the bridge.

`surfaces` is an optional array of gravel and dirt spans along the 3D centreline
(the same measure as `crossings`). Each entry has `start_m`, `length_m`, and a
`surface` label. On a trail the allowed labels are `gravel` and `off-road`
(compact dirt). Spans must not overlap; on a trail they must cover the lap
from 0 to the lap length without gaps larger than 1 mm. A road may omit
`surfaces` or list optional spans over any `RoadSurface` label; they do not
have to cover the lap. [`Course::surface_at`] still returns a crossing deck
surface when one wins over the bed.

### Optional course logic (`zones`, `landmarks`, `named_segments`, `galleries`, `cliffs`, `branch_roads`, `signs`)

All of these arrays are optional (omitted or empty is valid, preserving full
backwards compatibility with existing route files). Distances are in 3D
centreline metres on the stored forward course.

`zones` divides the course into non-overlapping scenic, scenery, and terrain
zones (`0 <= start_m < end_m <= length_m`). [`Course::zone_at`] resolves the
active zone in travel order, mirroring distances and swapping left/right
fields (`cut_side`, `enclosure`) when the course is reversed. `Field::set_course_zones`
uses `cut_side` to bias terrain relief into a rising hillside wall and open
valley drop-off (or canyon walls on both sides), smoothly faded over ~50 m at
zone boundaries while staying within `BANK_TAN`.

| Field | Default | Valid values |
| --- | --- | --- |
| `id` | required | Non-empty zone slug/label (e.g. `village`, `pine_gorge`, `balcony`) |
| `start_m`, `end_m` | required | Finite 3D metres (`0 <= start_m < end_m <= length_m`), non-overlapping |
| `enclosure` | `"open"` | `open`, `forest-tunnel`, `canyon-cut`, `open-left`, `open-right`, `village-lane` |
| `cut_side` | `"none"` | `none`, `left`, `right`, `both` |
| `scatter_density` | `1.0` | Finite float in `0.0..=3.0` |
| `crowds` | `"normal"` | `normal`, `none`, `low`, `high` |
| `furniture` | `"none"` | `none`, `stone-wall`, `wood-fence`, `parapet` (spawns `pp_alpine_parapet` on alpine themes), `pass-bollards` (spawns `pp_pass_bollards`), `timber-rail` (spawns `pp_timber_guardrail`), `snow-fence`, `snow-poles`, `guardrail`, `quay-wall`, `town-lamps`, `paved-street` (kit-authored town street: no automatic zone furniture, reflector posts, guardrails, crowds, or scatter within 30 m of the centreline) |
| `music` | omitted | Optional ride-music palette for this zone (granular moods, comma list, `track:<file>`, `silent`, or legacy course mood). See [music.md](music.md). |

`landmarks` pins specific landmarks along the course (`0 <= distance_m <= length_m`).
[`Course::landmarks_in_travel_order`] mirrors distances and flips `left`/`right`
when reversed. Zone boundaries and pinned landmarks also register as visual
beats in `./x course-check` (`ride-time-pacing`), and a landmark within ±120 m
of a summit satisfies `climb-crest-payoff`.

| Field | Default | Valid values |
| --- | --- | --- |
| `id` | required | Kit id or alias under `godot/kits/` (e.g. `village`, `hut`, `waterfall`, `arch`, `animals`, `barn`) |
| `distance_m` | required | Finite 3D metres (`0.0 <= distance_m <= length_m`) |
| `side` | `"right"` | `right`, `left`, `vista`, `span` |
| `road_m` | `24.0` | Lateral offset from centreline in `0.0..=150.0` m |
| `footprint_m` | `14.0` | Cleared footprint radius in `1.0..=80.0` m |
| `parallel_to_road` | `false` | `true` or `false` |

`named_segments` declares authored timed climb or sprint segments (named
`named_segments` in JSON so it does not collide with horizontal geometry
`segments`).

| Field | Default | Valid values |
| --- | --- | --- |
| `id` | required | Non-empty segment slug |
| `name` | required | Non-empty rider-facing name (e.g. `"Col du Pingouin"`) |
| `kind` | required | `climb` or `sprint` |
| `start_m`, `end_m` | required | Finite 3D metres in `0.0..=length_m`, `start_m != end_m` |
| `category` | omitted | Optional non-empty category label (e.g. `"HC"`, `"Cat 1"`..`"Cat 4"`) |
| `music` | omitted | Optional palette override while this segment is active; wins over zone and altitude palettes. See [music.md](music.md). |

On the route root, optional **`music_altitude`** is an array of bands:
`{"min_m": …, "max_m": …, "music": "…"}` (either bound may be omitted for an
open-ended range). Bands are sorted by ascending `min_m` when present;
elevation picks the first matching band with hysteresis at edges. Same `music`
string rules as zones. Theme JSON may also define `audio.music_altitude`; route
bands take priority when both apply. Details in [music.md](music.md).

`galleries` declares overhead alpine avalanche galleries and rock tunnels along
the centerline (`start_m >= 0.0`, `length_m >= 8.0`, `start_m + length_m <= length_m`,
non-overlapping). [`Course::reversed`] mirrors `start_m`, flips `left`/`right`
on `open_side`, and keeps the slice sorted by `start_m`. [`Course::gallery_at`]
handles closed-loop wrapping and open-course clamping. Entrance and exit portals
also count as visual beats in `./x course-check` (`ride-time-pacing`).

| Field | Default | Valid values |
| --- | --- | --- |
| `start_m` | required | Finite 3D metres (`>= 0.0`) where the structure begins |
| `length_m` | required | Finite covered length in metres (`>= 8.0`, `start_m + length_m <= length_m`) |
| `kind` | required | `avalanche-gallery` (open-sided pillared snowshed) or `rock-tunnel` (enclosed stone barrel-vault tunnel) |
| `open_side` | `"right"` | `right`, `left`, `vista`, or `span` — valley-facing open side for `avalanche-gallery` (ignored for `rock-tunnel`) |

`cliffs` declares designed heightfield cliff faces beside the carriageway
(`start_m >= 0.0`, `length_m >= 8.0`, `start_m + length_m <= length_m`).
Faces may overlap each other or galleries. [`Course::reversed`] mirrors
`start_m`, flips `left`/`right` on `side`, and keeps the slice sorted by
`start_m`. `closed_course_field` calls `Field::set_cliffs` after gallery
mound fill. For large natural cliffs, shape the landform with a
[trough](trough.md).

| Field | Default | Valid values |
| --- | --- | --- |
| `start_m` | required | Finite 3D metres (`>= 0.0`) where the face begins |
| `length_m` | required | Finite covered length in metres (`>= 8.0`, `start_m + length_m <= length_m`) |
| `side` | required | `left` or `right` — rider side of the steep face |
| `toe_m` | `7.2` | Lateral distance where the face starts rising (`> 5.2`, carriageway stays protected) |
| `crest_m` | `9.0` | Lateral crest distance (`> toe_m`) |
| `crest_height_m` | `16.0` | Crest height above road bed at full strength (`> 0`) |
| `slope_limit` | `20.0` | Maximum face slope as rise/run (`> 0`, matches `CLIFF_SLOPE_LIMIT`) |
| `fade_m` | `36.0` | Back-bench length past the crest into the hill (`> 0`) |

`branch_roads` adds short side roads that leave the main road. They are
scenery only: the rider cannot take them and they do not rejoin the route.

| Field | Default | Valid values |
| --- | --- | --- |
| `at_m` | required | Junction position in 3D metres (`0.0 <= at_m < length_m`) |
| `side` | required | `left` or `right` |
| `angle_deg` | `65.0` | Angle away from the forward direction of travel in `20.0..=160.0` |
| `length_m` | `70.0` | Spur length in `15.0..=250.0` m |
| `width_m` | `5.8` | Ribbon width including shoulders in `3.0..=9.0` m |
| `surface` | `"smooth"` | A `RoadSurface` label |
| `grade_pct` | `0.0` | Average grade away from the main road in `-18.0..=18.0` |
| `closed_gate` | `false` | `true` puts a barrier gate across the spur about 16 m in |
| `label` | omitted | Optional non-empty note for authors |

`signs` places roadside welcome and distance signs. Its fields are in
[signs.md](signs.md).

```json
{
  "horizon_bearing_rad": 0.72,
  "zones": [
    {
      "id": "balcony",
      "start_m": 5800.0,
      "end_m": 7100.0,
      "enclosure": "open-right",
      "cut_side": "left",
      "scatter_density": 0.5,
      "crowds": "low",
      "furniture": "parapet"
    }
  ],
  "landmarks": [
    {
      "id": "hut",
      "distance_m": 12850.0,
      "side": "left",
      "road_m": 28.0,
      "footprint_m": 16.0,
      "parallel_to_road": false
    }
  ],
  "named_segments": [
    {
      "id": "col_du_pingouin",
      "name": "Col du Pingouin",
      "kind": "climb",
      "start_m": 6996.0,
      "end_m": 12192.0,
      "category": "Cat 1"
    }
  ]
}
```

The checked-in loop is generated by
`courses/penguin_pass/generate.rs`: straights and arcs
with known radii, about 16.5 km long with about 650 m of ascent, viaduct
breathers on straight segments, and a balanced descent. The
`generate_penguin_pass` bin writes
`godot/routes/penguin_pass/route.json` (validated before replace).

## Bike model

For what HUD km/h and km mean versus trainer wheel speed, FIT distance,
and hardware checks, see [speed-and-distance.md](speed-and-distance.md).

Point mass. Grade percent is rise over horizontal run, so the road
angle is `theta = atan(grade_pct / 100)`.

```text
F = P / max(v, 0.5 m/s)
    - m g sin(theta)
    - m g Crr cos(theta)
    - 0.5 * rho * CdA * v^2
a = F / m
```

When a ride has a parsed [`Course`], [`Ride::step`] multiplies the rider's
`Crr` by [`surface_crr_multiplier`] for the deck or bed at the current lap
distance ([`Course::surface_at`]). Smooth asphalt is `1.0`; concrete plates
`1.05`; wooden boards and cattle grids `1.15`; brick `1.35`; soft cobbles
`1.45`; hard cobbles `1.60`; gravel `1.75`; packed dirt (`off-road`) `1.90`;
ice `0.85`. The stored rider profile is unchanged — only the force balance
for that step sees the scaled value. Roads with no surface span keep `1.0`.

At 0 W an extra coast deceleration is subtracted from `a` (not folded into
Crr or CdA):

```text
grade_keep = clamp((grade_pct + 3.5) / 2, 0, 1)
low        = clamp(1 - v / 6 m/s, 0, 1)
extra      = (0.18 + 0.45 * low) * grade_keep m/s²
a         -= extra   // only when power is 0
```

Coasting on the flat or a gentle grade therefore comes to a stop instead of
crawling at walking pace. The term fades out by about -3.5% grade so a real
descent still accelerates and rolls.

| Constant | Value |
| --- | --- |
| `g` | 9.80665 m/s² |
| `rho` | 1.225 kg/m³ |
| `BRAKE_DECEL_MPS2` | 6.0 m/s² (firm road-bike braking, about 0.6 g) |
| Low-speed floor | 0.5 m/s (`LOW_SPEED_FLOOR_MPS`; was 1.0 m/s before the Neo standing-start trace) |
| Descent cap | 80 km/h (22.222 m/s) |
| Integration step | at most 0.05 s |
| Longest `dt` | 60 s, then clamped |

`m` is rider mass plus bike mass. `Crr` and `CdA` come from
`RiderProfile`. FTP is not used. Negative power is coasting. Below
0.5 m/s the propulsive force is `P / 0.5 m/s`, so a standing start does not
divide by zero and does not explode. At and above 0.5 m/s, `force * speed`
equals `P` before the resistance terms.

`acceleration_mps2` returns that acceleration and does not clamp it.
`Ride` integrates with semi-implicit Euler, holds speed in
`0..=80 km/h`, and sub-steps any `dt` above 0.05 s. The bike stops on a
climb; it does not roll backwards. The elapsed clock stays at 0 until
the first sample with power above 0 W, then it keeps running while the
rider coasts or stands. A zero, negative, or non-finite `dt` leaves the
ride unchanged.

`Ride::set_brake(amount)` takes a brake level in `0.0..=1.0` (non-finite
values become `0.0`; the amount is clamped). `Ride::brake` reads it back.
While braking, propulsive drive is scaled by `(1 - brake)` and
`brake * BRAKE_DECEL_MPS2` is subtracted from longitudinal acceleration.
Speed still clamps to `0..=MAX_SPEED_MPS`, so holding the brake slows the
bike to a stop and keeps it stopped on steep descents. Recorded and reported
`Telemetry::power_w` stays the rider's real power, not the scaled drive.

`Ride::set_rider` replaces the profile used by later steps. Speed,
distance, lap, and elapsed time stay where they are. The profile is
stored as given, the same as `Ride::new`. A non-positive or non-finite
total mass does not poison the ride: the next step treats that mass as
zero acceleration, so speed stays finite.

For the default rider (75 kg + 9 kg, CdA 0.32 m², Crr 0.004) the force
balance settles at 34.2 km/h at 200 W on the flat, and 12.6 km/h at
250 W on an 8% grade.
