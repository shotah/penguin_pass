# Course and bike physics

`pp-course` is the road and the longitudinal bike model. It does not
link Godot or Bluetooth. The Godot extension samples the centerline to
build the mesh and calls `Ride::step` each frame.

## Penguin Pass

Flagship 25 km alpine loop ([flagship-penguin-pass.md](flagship-penguin-pass.md)).
The start line sits in the valley village on a flat sprint, heading west.
Seven lower and upper switchback legs (60 m alpine hairpins) climb past a
mid-climb viaduct breather to an 11% summit kick, a rolling pass saddle
crests near 803 m, and a sweeping five-leg descent (84 m hairpins) returns
through a gorge viaduct to the village straight.

| | |
| --- | --- |
| Lap length | 24 992.7 m along the 3D centerline |
| Total ascent | 823.5 m (equals the descent) |
| Named climb segment | 6 744–11 322 m (4 578 m, +8.8% average); lower climb 1 266–5 831 m (+8.0%) |
| Elevation | 0 m at the line, crest 802.8 m at 11 919 m |
| Grade | −10.35% to +11.00%, sampled every 1 m |
| Steepest grade change | 0.25 percentage points per meter |
| Minimum horizontal radius | 60.0 m (climb hairpins 60 m, descent hairpins 84 m) |
| Minimum plan clearance | 120.0 m, ignoring stretches within 220 m along the centerline |
| Footprint | 4 268.2 m east-west by 840.0 m north-south, centered on the origin |
| Crossings | Valley creek bridge at 120 m; three 44 m stone viaducts at 6 079 m, 11 204 m, and 19 098 m |

Acts along the lap: valley base and sprint (~0–1.2 km and the closing
~1.2 km flat), lower forest switchbacks (~1.2–5.6 km), mid-climb viaduct
breather (~5.6–6.9 km at 2.0%), upper alpine hairpins (~6.9–11.1 km
finishing with an 11.0% summit kick), rolling pass saddle (~11.2–14.1 km,
±4.5% waves with summit-ridge viaduct), and sweeping descent (~14.1–23.7 km
starting with a −10.35% chute and a −1.88% gorge viaduct shelf). A default
rider at a steady 200 W takes about 77 minutes for the lap, about 58 minutes
on the climb.

Distance below is meters along the 3D centerline. The grade spans in
the file are measured along horizontal distance, which is a few tenths
of a percent shorter. Elevation is meters above the start line. Grade
is percent, positive uphill.

```text
3D m   grade
   0   .......... valley sprint & creek bridge
1300   ########.. lower forest switchbacks
5700   ##........ mid-climb breather & viaduct 1
7000   #########. upper alpine hairpins
10000  ########## 11% summit kick
11200  ####...... summit viaduct 2 & pass saddle
14300  ########## steep upper descent chute
19100  ##........ gorge viaduct 3 shelf
20000  ########.. sweeping lower descent
23700  .......... village sprint
```

| Distance (m) | Elevation (m) | Grade (%) |
| --- | --- | --- |
| 0 | 0.00 | 0.00 |
| 120 | 0.00 | 0.00 |
| 1 500 | 11.47 | 8.60 |
| 3 000 | 134.67 | 9.20 |
| 5 000 | 307.44 | 8.80 |
| 6 100 | 368.16 | 2.00 |
| 8 000 | 479.96 | 9.50 |
| 10 500 | 710.04 | 11.00 |
| 11 200 | 782.03 | 0.08 |
| 11 900 | 802.72 | 0.38 |
| 14 500 | 749.06 | −10.35 |
| 17 000 | 514.63 | −7.90 |
| 19 100 | 357.08 | −1.88 |
| 21 900 | 140.20 | −5.19 |
| 23 700 | 2.17 | −7.65 |
| 24 993 | 0.00 | 0.00 |

## Coordinates

Meters, right-handed, Y up. A position is `[x, y, z]`: `x` east, `y`
elevation, `z` north. Heading zero points toward +x. A positive arc
angle turns toward +z (left if you are facing +x).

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

Built-in handcrafted routes ship as one subfolder per id under
`godot/routes/<id>/route.json` (for example `penguin_pass` and
`lonely_road`). At runtime the Godot extension also scans
`res://routes/` and `user://routes/` for more closed loops.

Custom routes can use either layout:

- Subfolder: `user://routes/<id>/route.json`
- Flat file: `user://routes/<id>.json`

The route id must be a lowercase slug (`[a-z][a-z0-9_-]*`). On Linux,
Godot maps `user://` to
`~/.local/share/godot/app_userdata/Penguin Pass/routes/`.

Each JSON file may include optional metadata fields on the root object
(alongside `name`, `start`, `segments`, `grade`, `crossings`, and `surfaces`):

| Field | Default | Valid values |
| --- | --- | --- |
| `closed` | `true` | `true` for a loop; `false` for a finite open road |
| `kind` | `"road"` | `road` for a paved course, or `trail` for a gravel and dirt bed with no paved road |
| `description` | `""` | Any string (course-picker blurb) |
| `theme` | `"alpine"` | Theme file stem under `godot/themes/` (e.g. `alpine`, `desert`, `farmland`) |
| `mood` | `"energetic"` | `energetic`, `cruising`, or `solitary` (ride music) |
| `bots` | `true` | `true` or `false` — when `false`, the route rides without pacing bots |

Invalid JSON, or a **closed** course whose geometry does not close, is
rejected at parse time. The picker skips ids that fail slug validation.

The file is a horizontal path plus a grade profile along horizontal
distance. Segment lengths and arc radii are meters. Arc angles are
radians, positive left. Grade spans must sum to the horizontal length,
meet at the same grade on closed loops (no steps), stay within ±100%,
and bring the elevation back to the datum on closed loops. Open courses
may step grade between spans. Penguin Pass itself stays within ±12%.

```json
{
  "name": "Penguin Pass",
  "start": { "x": 0.0, "z": 0.0, "heading_rad": 3.141592653589793 },
  "segments": [
    { "type": "line", "length_m": 246.046 },
    { "type": "arc", "radius_m": 44.288, "angle_rad": -3.141592653589793 }
  ],
  "grade": [
    { "type": "hold", "length_m": 246.046, "grade_pct": 0.0 },
    { "type": "smooth", "length_m": 268.016, "to_grade_pct": 8.516 },
    { "type": "wave", "length_m": 529.0, "amplitude_pct": 7.0, "cycles": 2 }
  ]
}
```

`smooth` eases from the previous grade to `to_grade_pct` with a
smoothstep, so the grade and its slope match the spans on either side.
`wave` is `amplitude_pct * sin(2π * cycles * s / length)` and must start
from 0%.

`crossings` is an optional array of deck openings (bridges and similar).
Each entry has `start_m`, `length_m`, and `drop_m` in 3D centreline metres
(the same measure as `position_at` sampling), plus a `surface` label such as
`wooden-boards` or the other `RoadSurface` kebab names in `pp-core`. Distances must
stay inside one lap without wrapping past the start line; spans must not
overlap. A crossing does not change the grade profile. Penguin Pass names
four crossings: the valley creek bridge at 120 m (`wooden-boards`, 11.6 m),
and three alpine viaduct decks at about 6.4 km, 10.9 km, and 19.9 km
(`smooth`, 44 m each, 26 m gorge drop). Omitted or empty `crossings` is valid.

`surfaces` is an optional array of gravel and dirt spans along the 3D centreline
(the same measure as `crossings`). Each entry has `start_m`, `length_m`, and a
`surface` label. On a trail the allowed labels are `gravel` and `off-road`
(compact dirt). Spans must not overlap; on a trail they must cover the lap
from 0 to the lap length without gaps larger than 1 mm. A road may omit
`surfaces` or list optional spans over any `RoadSurface` label; they do not
have to cover the lap. [`Course::surface_at`] still returns a crossing deck
surface when one wins over the bed.

The checked-in loop is generated by
`crates/pp-course/examples/generate_penguin_pass.rs`: straights and arcs
with known radii, scaled to 25 000 m and about 800 m of ascent, viaduct
breathers on straight segments, and a balanced descent. The example writes
a scratch file under `/tmp`, checks the spec, and replaces the embedded
JSON with one rename.

## Bike model

Point mass. Grade percent is rise over horizontal run, so the road
angle is `theta = atan(grade_pct / 100)`.

```text
F = P / max(v, 1 m/s)
    - m g sin(theta)
    - m g Crr cos(theta)
    - 0.5 * rho * CdA * v^2
a = F / m
```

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
| Low-speed floor | 1 m/s |
| Descent cap | 80 km/h (22.222 m/s) |
| Integration step | at most 0.05 s |
| Longest `dt` | 60 s, then clamped |

`m` is rider mass plus bike mass. `Crr` and `CdA` come from
`RiderProfile`. FTP is not used. Negative power is coasting. Below
1 m/s the propulsive force is `P / 1 m/s`, so a standing start does not
divide by zero and does not explode. At and above 1 m/s, `force * speed`
equals `P` before the resistance terms.

`acceleration_mps2` returns that acceleration and does not clamp it.
`Ride` integrates with semi-implicit Euler, holds speed in
`0..=80 km/h`, and sub-steps any `dt` above 0.05 s. The bike stops on a
climb; it does not roll backwards. The elapsed clock stays at 0 until
the first sample with power above 0 W, then it keeps running while the
rider coasts or stands. A zero, negative, or non-finite `dt` leaves the
ride unchanged.

`Ride::set_rider` replaces the profile used by later steps. Speed,
distance, lap, and elapsed time stay where they are. The profile is
stored as given, the same as `Ride::new`. A non-positive or non-finite
total mass does not poison the ride: the next step treats that mass as
zero acceleration, so speed stays finite.

For the default rider (75 kg + 9 kg, CdA 0.32 m², Crr 0.004) the force
balance settles at 34.2 km/h at 200 W on the flat, and 12.6 km/h at
250 W on an 8% grade.
