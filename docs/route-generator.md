# Route generator

`pp-routegen` builds a rideable course from a seed, a distance, and a
terrain character. It does not link Godot. The output is the JSON
`pp-course` already parses, so a course picker can hand the text to
`Course::from_str` and the existing world builder will mesh it.

The same `RouteSpec` always produces the same bytes. That mapping is a
compatibility promise: players will share seeds. Draws come from ChaCha12
(`rand` 0.10.4 `rngs::ChaCha12Rng`; locked bytes moved with this bump).
Attempt 0 is seeded with the spec
seed. A rejected candidate uses SplitMix64 of
`seed + attempt * 0x9E3779B97F4A7C15` and tries again, at most 40 times.

## Spec

`RouteSpec` is a name, a `u64` seed, a distance in meters, and a terrain.
Distance must be finite and from 2 km to 100 km. The name is trimmed,
non-empty, at most 64 characters, and free of control characters.

`Terrain::Preset` expands to these numbers. Grades are percent. Lengths
and radii are meters. `twist` runs from 0 (straighter) to 1. Grade rate
is percentage points per meter of horizontal road. Switchback radius is
the floor for a hairpin; ordinary bends use the larger minimum radius.
Ascent is meters of climbing per kilometre of 3D route.

| | Flat | Rolling | Mountain | Desert |
| --- | ---: | ---: | ---: | ---: |
| Ascent, m per km | 4 | 15 | 25 | 11 |
| Max uphill, % | 2 | 6 | 10 | 7 |
| Max downhill, % | 2 | 6 | 10 | 6.5 |
| Typical climb, m | 2000 | 1100 | 8000 | 7000 |
| Min bend radius, m | 55 | 34 | 42 | 85 |
| Switchback radius, m | 55 | 34 | 26 | 85 |
| Twist | 0.22 | 0.55 | 0.80 | 0.18 |
| Climb hairpins per 10 km | 0 | 0 | 6 | 0 |
| Max grade rate, pp/m | 0.08 | 0.18 | 0.22 | 0.10 |

`Terrain::Custom` takes the same struct. The builder treats it as a
mountain when it asks for switchbacks and grades of at least 5%, as a
desert when it is straight and wide, as flat when the cap is 2.5% or
less, and as rolling otherwise. A target ascent that cannot fit under
the grade caps is rejected: at most about 40% of the route can be
climbing at the cap.

## How a loop is built

Flat, rolling, and desert routes are one closed chain of straights and
circular arcs. Every turn has the same sign and the angles sum to exactly
one full circle, so the heading closes and the shape stays a simple
rounded polygon. Two straights whose headings are not parallel are solved
so the polygon also closes in position. The start line is the middle of
one straight, split across the seam, and that straight is at least 150 m
after scaling. Corner radii start at the preset floor and are often
wider; desert bends are several times the 85 m floor when the loop is
long enough.

A mountain is the same kind of closure with a different plan, in the
spirit of the hand-tuned Penguin Pass loop. An odd number of climb legs
and a smaller odd number of descent legs are joined by 180° hairpins.
The climb stack and the descent stack grow in opposite directions. A
short bow and an east-west ridge sit between them. Descent radius is
searched until the northing error is gone; one straight then cancels the
easting error. Length is moved onto the ridge until the two stacks sit
side by side instead of on top of each other. Hairpin count follows
`switchbacks_per_10km`, capped so a valley does not turn into a comb
(about 8 hairpins on a short loop, up to 24 on a very long one).

Either plan is scaled so every length and radius grows or shrinks
together. A closed chain of lines and arcs stays closed under that
scale. The scale is chosen so the 3D centerline, not the horizontal
length, matches the requested distance. `pp-course` is what finally
measures that length.

The generator still designs a grade profile of hold, smooth, and wave
spans. Smoothsteps ease between pitches, so the grade matches at every
join and the slope is zero at the ends of a transition. Transition
length is at least `1.5 * |change| / max rate`, which keeps the steepest
slope of the smoothstep inside the preset rate. A climb is not one
constant grade: a body pitch, a breather, a steeper kick, and another
body, then back to 0%. Desert climbs keep most of their length at a
shallow drag and put a short ramp near the cap. A descent is the same
shape below zero, scaled so its drop cancels the climb. Waves, when a
crest is long enough, start and end at 0% and add a little extra ascent
without changing the net. Several hills split a long route so no peak
has to carry the whole ascent. Elevation therefore starts at 0 m, stays
non-negative, returns to 0 m, and stays under 2000 m. Total ascent is
within 12% of the target, and at least within 3 m.

Published JSON stores a sampled `[x, y, z]` `centerline` and omits
`grade`. Generated loops use the parameterized `pp-course` bake: sample
every `5 m`, thin at `0.02 m`, round coordinates to millimetres, then
pretty-print with `centerline`, `segments`, and `surfaces` on one line
each. That denser sample keeps the ridden Catmull-Rom path inside the
radius floors. Built-in generators still sample every `10 m` and thin at
`1.0 m`. Ride elevation and grade come from the stored centreline.
Planform `segments` stay in the file. After the bake, the generator
rejects a candidate whose ridden radius, sampled every `2 m`, sits more
than `0.8 m` under the floor.

If a candidate fails closure, radius, the 150 m flat, clearance,
footprint, grade limits, or ascent, the next attempt uses the derived
sub-seed. The published route is the first success.

## Guarantees

These are checked on the parsed `Course`, not only on the generator's
own numbers.

| Check | Bound |
| --- | --- |
| Parses | `Course::from_str` returns ok. That enforces position within 1 mm, heading within 1e-5 rad, grade continuous across the seam, and net elevation within 1 mm. |
| Length | 3D centerline within 1 m of the request. |
| Start straight | At least 150 m of nearly constant heading and grade within 0.3% of flat, counting both sides of the start line. |
| Radius | Ordinary bends at least the preset minimum. Hairpins, sweeps steeper than about 126°, at least the switchback radius. |
| Clearance | Centerlines at least 25 m apart when the along-track gap is at least 160 m, including across the start line. The generator rejects anything under about 31 m on a 4 m sample before it will emit the route. |
| Grade | Inside the preset caps, sampled every 1 m. Change per meter inside the preset rate, with a small allowance for the 3D sample and `f32`. |
| Elevation | From 0 m up to 2000 m. Net zero because the parser accepted it. |
| Ascent | Within 12% of ascent-per-km times distance, or 3 m, whichever is larger. |
| Footprint | Longest side at most 46% of the distance and at least 3% of it, and no more than 5.5 times the shorter side. A circle is about 32% of its circumference across. The 3% floor is low on purpose: a switchback pass packs a lot of road into a valley, and a 1 km knot of a 100 km route is still rejected. |
| Determinism | Two calls with the same spec return identical JSON. |

Tests cover a large per-preset seed matrix at typical distances, plus
2 km and 100 km edge lengths. Clearance on that suite is brute force.
A few routes in each batch are also sampled every 4 m.

Fingerprints of the canonical published distance-preset routes, FNV-1a 64 of the JSON:

| Route | Fingerprint |
| --- | --- |
| Desert 10 km, seed 7 | `213641d90dd1175b` |
| Mountain 10 km, seed 11 | `d8c53841c01f4e0a` |
| Rolling 5 km, seed 3 | `f38bd5f1df36593e` |
| Flat 2 km, seed 1 | `99aebb57f1f03f2b` |

Those road fingerprints are unchanged by the trail ride kind.

## Trail ride kind

`RouteSpec` defaults to a paved **road**. [`RouteSpec::trail`](crate::RouteSpec::trail)
sets `CourseKind::Trail`. A trail keeps the terrain preset’s grades and
theme, but the horizontal path **weaves**: one start/finish straight stays
flat (about 150 m total across the seam) for the grade profile; everywhere
else, straights longer than about 40 m become a seeded `corridor_weave`
random walk inside a lateral corridor of ±13 m (scaled by `sweep_cap`) that
returns exactly to the spine. Straight runs are tiered short, medium, and
long up to about 175 m (220 m after a tail merge), mixed with two-arc S-jogs
(radii 20–54 m) and three-arc chicanes (radii 19–50 m), sometimes with short
diagonal legs; turn direction is independent each time, biased back toward the
spine near the corridor edge rather than strict alternation, with sweeps from
0.20 to 0.70 rad scaled by `sweep_cap`. Chord starts are straight about 65%
of the time; after a turn, about 76% straight and 24% chain another turn,
for roughly 55–61% straight and 39–45% curved on the flagship 10 km gravel
routes, with arc radius at least 14 m. Road specs never enter that weave
step. The grade step also sees raised caps on trails: uphill `+4` percentage
points (capped at 16), downhill `+8` (capped at 20), and grade rate `×1.5`
(capped at 0.40). After the loop closes, the generator lays alternating
gravel and off-road spans on the 3D lap. Road specs do not write `kind` or
`surfaces`.

Published gravel rides (FNV-1a 64 of the JSON):

| Route | Fingerprint |
| --- | --- |
| Rolling gravel 10 km, seed 13 | `fafff8adb46c4381` |
| Desert gravel 10 km, seed 17 | `fe1f4cb0566fb7ef` |

## Pictures

![10 km desert, seed 7](img/routes/desert-10km.png)

A rounded desert loop. The climb is one long drag with a steeper ramp,
then a matching descent. The polygon is a bit even for a track that grew
around real country.

![10 km mountain, seed 11](img/routes/mountain-10km.png)

Switchbacks up one side of a valley and wider turns down the other. The
ladders are very parallel, which is what a built hairpin road looks like,
and the profile is a single col.

![5 km rolling, seed 3](img/routes/rolling-5km.png)

A short country loop. The corners are still fairly regular. The hills
are not copies of each other.

![40 km mountain, seed 21](img/routes/mountain-40km.png)

Two switchback walls joined by a valley road, and four climbs of
different sizes. The walls are still combs. On a long mountain the grade
also flips along a ladder, so one wall is not a single uninterrupted
climb.

![100 km flat, seed 42](img/routes/flat-100km.png)

A large county loop, gentle bends, a few metres of rise per kilometre.
It reads as a big polygon more than a lane that wandered between farms.

![Same 10 km desert spec, seeds 1 through 6](img/routes/desert-10km-seeds.png)

Six seeds of one spec. The loops are the same kind of shape and not the
same shape.

JSON for the 10 km desert and the 10 km mountain sits next to the
pictures: `docs/img/routes/desert-10km.json` and
`docs/img/routes/mountain-10km.json`.

## Timing

Release build, one call to `generate`, this machine:

| Route | Time |
| --- | ---: |
| 10 km desert, seed 7 | 16 ms |
| 100 km flat, seed 42 | 327 ms |
| 100 km mountain, seed 9 (4 attempts) | 323 ms |

Debug is slower because `Course::from_str` integrates the centerline
every 5 cm. The same 100 km flat route took 3.3 seconds in debug. A
100 km route is still well under a second in release.

## Endless road

Finite open routes use JSON `"closed": false`. Built-in loops omit the
field or set `"closed": true`. A closed course still must close in
position, heading, net elevation, and grade. An open course skips those
checks; distance clamps at the ends instead of wrapping.

[`PathSample`](../../crates/pp-course/src/path.rs) is the sampling trait
for ride integration: `Course` wraps when `closed` is true;
`EndlessRoute` reports no length and never wraps. [`Ride::on_path`]
builds a ride on any `Arc<dyn PathSample>`.

`EndlessRoute` is the endless centerline. It is a pure function
of `(seed, distance)`. The road is cut into 2000 m sections of 3D
centerline. Section `i` depends only on the seed and `i`, plus a solved
bulge amplitude that is cached for the last 8 sections. Easting advances
1640 m per section. Northing and elevation are sums of sines. A
zero-slope bump in the middle of each section is sized so the section's
arc length is the full 2000 m; any residual is a uniform reparameterization,
so the join at `i * 2000` is the same point from both sides. Heading stays
inside about ±0.95 rad of east, so x is strictly increasing and the road
cannot cross itself. Elevation stays between roughly 50 m and 900 m for
any distance. `position_at`, `tangent_at`, `elevation_at`, and
`grade_pct_at` use the same axis convention as `Course` (x east, y up,
z north, heading 0 toward +x). Negative or non-finite distances sample
the start. They do not wrap.

Open-road plumbing in `pp-course`:

1. **`closed` in route JSON** — default true; when false, skip loop closure
   checks and clamp distance instead of wrapping.
2. **`PathSample` + `Ride::on_path`** — geometry and integration use the
   trait; lap wrapping follows `wraps()` and `length_m()`.
3. **`EndlessRoute: PathSample`** — seed-stable sampling with no lap length.
4. **World streaming** — `pp-world` [`ChunkPlanner`](../../crates/pp-world/src/planner.rs)
   with [`Route`](../../crates/pp-world/src/route.rs) for `EndlessRoute`.
   Godot (`pp-godot` [`EndlessWorld`](../../crates/pp-godot/src/world/stream.rs))
   primes and updates chunks each frame; the sliding field uses a short
   `use_relief_reach` bake (~1 km pad) and the theme snow line. Field refresh
   is every 768 m along the road; the road ribbon refreshes every 256 m.
   Closed loops bake every corridor chunk at install time (async
   `CourseLoadJob`; see [game.md](game.md#non-blocking-course-loading)).

The session catalog includes **Endless Road** (`CourseChoice::Endless { seed }`).
Settings save it as `[course]` with `endless = true` and `seed`. The ride uses
[`Ride::on_path_at`](../../crates/pp-course/src/ride.rs) at **512 m**
(`ENDLESS_START_M`) so the HUD odometer stays at 0 while world streaming
has asphalt behind the start (no lap, no reverse, solitary / no bots). The picker previews
the first 10 km for map and profile. Multiplayer does not offer endless yet.
Landmarks, scatter, fish arches, and segment banners are omitted on endless
rides until a windowed builder exists.

A course picker does not need any of that for a finite loop:

```text
Random closed loop: distance, terrain, seed
    → RouteSpec
    → generate
    → json
    → Course::from_str
```

`examples/generate.rs` writes that JSON and an SVG map:

```text
cargo run -p pp-routegen --example generate -- \
  --seed 7 --distance-km 10 --preset desert \
  --name "Desert 10 km" --out route.json --svg route.svg
```

## Organic routes, compound easements, and blueprints

v1 [`generate`](../../crates/pp-routegen/src/generate.rs) remains permanently
byte-for-byte locked so existing shared seeds keep their exact JSON. New course
authoring and non-robotic generated routes use three additive modules built
against [course-design.md](course-design.md):

- **Compound corner easements (`easement`)** — [`apply_easements`](../../crates/pp-routegen/src/easement.rs)
  and [`solve_compound_arc`](../../crates/pp-routegen/src/easement.rs) upgrade
  tight circular bends (`R < 120 m`) into symmetric 3-arc compound curves
  (`R_e -> R_a -> R_e`, default `R_e = 2.2 * R_a`, `18%` transition sweep per
  side). Exact tangent shortening `Δt` on flanking straights (or exact
  zero-shortening in-place solving for `180°` hairpins) preserves entry/exit
  tangents and loop closure to `< 1e-6 m` and eliminates `corner-easement`
  linter warnings.
- **Declarative course blueprint compiler (`blueprint`)** — [`Blueprint`](../../crates/pp-routegen/src/blueprint.rs)
  compiles either an arbitrary non-convex closed 2D waypoint polygon
  (`Blueprint::from_waypoints`) or high-level [`BlueprintStep`] macros
  (`Straight`, `Bend`, `Meander`, `SwitchbackCluster`, `ClosureA`, `ClosureB`,
  `Mark`) into an eased, closed, 3D-fitted `route.json`, parsed `Course`, and
  `CourseLintReport`. Automatic grades use [`ClimbPersonality`] (`Progressive`,
  `Staircase`, `FalseFlatWall`, `PunchyRollers`, `SteadyTempo`), reserve a
  `>= 100 m` crest breather, ease uphill tight bends (`R < 75 m`) by
  `~3.0 pp`, and pre-ease tight descents (`R < 55 m`) above `-7.0%` starting
  `>= 60 m` before entry.
- **Organic route generator (`generate_organic`)** — [`generate_organic`](../../crates/pp-routegen/src/organic.rs)
  accepts the same [`RouteSpec`] (all distance presets, `Terrain::Custom`, and
  `CourseKind::Trail`) and produces deterministic, non-convex closed routes.
  The course picker **Random closed loop** card builds with `generate_organic` and stores
  `geometry = "organic"` plus the chosen theme in settings. Saved rides without
  those keys still rebuild with locked v1 [`generate`].
  - *Flat / Rolling / Desert:* mixes left and right turns
    (`minority_turn_fraction >= 0.25`) by carving exact collinear macro
    S-meanders and varied straight lengths into a closed skeleton, then
    applying compound easements.
  - *Mountain:* replaces parallel East–West combs with asymmetric, skewed-heading
    2–3 hairpin clusters (varied radii and leg lengths) separated by scenic
    balcony traverses, a panoramic ridge crest breather, and a fast flowing
    sweeping canyon descent.
  - Every candidate is validated with `pp_course::lint_course` and accepted
    only with zero linter errors, zero `anti-comb` findings, and zero
    `corner-easement` warnings on paved roads.
  - The preset × distance × seed lint matrix lives in
    [`organic_properties.rs`](../../crates/pp-routegen/tests/organic_properties.rs)
    and runs with `./x test-integration`. It is not part of `./x test-unit`.
