# Course design guide

Binding geometry, physics-coupling, narrative, and pacing rules for every
handcrafted and generated route in Penguin Pass.

[course.md](course.md) owns the JSON schema, coordinate system, and bike
physics equations. [course-height.md](course-height.md) records the stored
`[x, y, z]` centreline: ride elevation is the interpolated `y`, and ride
grade is derived from those points. [art-direction.md](art-direction.md) owns the 3D visual
style, biome palettes, and road-corridor clearance. This guide owns how a road
should feel to ride and look from the saddle—and the automated quality gate
every course must pass before shipping.

Built-in handcrafted loops are authored in [`courses/<id>/generate.rs`](../courses/penguin_pass/generate.rs)
(with helpers under `courses/<id>/`), checked in as
[`godot/routes/<id>/route.json`](../godot/routes/penguin_pass/route.json).
Edit the generator, regenerate the JSON, then run the review gate below. Generators
do not live under `crates/pp-course`.

## Core principles

1. **Cyclist-first scale.** Design in **simulated 200 W ride-time**, not raw
   kilometres. For the default rider (`75 kg` + `9 kg` bike, `CdA 0.32 m²`,
   `Crr 0.004`), steady 200 W produces radically different speeds by grade:

   | Terrain | Grade | 200 W speed | Time per 1 km |
   | --- | --- | --- | --- |
   | Flat / false flat | `0%` to `+1%` | ~`34 km/h` (`9.5 m/s`) | ~`105 s` |
   | Steady climb | `+6%` | ~`15 km/h` (`4.2 m/s`) | ~`240 s` |
   | Steep alpine pitch | `+8%` to `+10%` | ~`9–12 km/h` (`2.5–3.3 m/s`) | ~`300–400 s` |
   | Fast descent | `−8%` to `−10%` | ~`65–75 km/h` (`18–21 m/s`) | ~`48–55 s` |

   A 600 m flat straight is a brisk `63 s`. The same 600 m straight at `+10%`
   is a gruelling `4+ minute` tunnel unless broken by bends, grade shifts, or
   landmarks.
2. **Terrain-coherent routing.** Roads follow valleys, river benches, hillside
   contours, mountain saddles, and ridge shelves. Never lay out an arbitrary
   polygon floating over flat terrain.
3. **Compression → Release framing.** Alternate enclosed corridors (wooded
   gorges, rock cuts, canyon walls, tree alleys) with sudden horizontal and
   vertical openings (stone viaducts, cliff balconies, valley meadows, summit
   saddles). Exposure only feels earned after enclosure.
4. **Anticipation ("weenies") & Earned Height.** Place distant hero landmarks
   (pass huts, spires, viaduct arches, volcanic cones) inside the rider's
   forward sightline minutes before arrival so the eye always has a target.
   On sustained climbs, let upper legs overlook lower road ribbons and valley
   floors so the cyclist physically sees the vertical gain they earned.
5. **Distinct Roster Identity (No Biome Reskins).** Every new built-in course
   must stand apart from existing shipped courses on at least **two structural
   axes** — planform topology (e.g., coastal ring, terraced mountain loop,
   multi-lobe valley circuit, lollipop headland, fast urban crit — not another
   identical Figure-8), elevation signature (single col vs. punchy sawtooth
   rollers vs. dual-peak stage vs. flat tempo circuit), and act ordering. A new
   course should change *how the ride feels*, not just swap textures and props.

### Not this

| Avoid | Why | Do instead |
| --- | --- | --- |
| Reusing an existing course's planform & act template | Feels like a biome reskin when turn sequence, crossing, and climb rhythm repeat | Choose a fresh topology, climb archetype, and act order distinct from shipped courses |
| Single-sign convex rectangles or ovals | Feels robotic and loops endlessly in one direction | Mix left and right turns (`>= 25%` minority turn share) |
| Parallel switchback combs (`>= 4` identical 180° hairpins) | Looks machine-generated and traps the rider in repetitive zig-zags | Cluster 2–3 varied hairpins separated by scenic traverses or viaduct shelves |
| Abrupt straight-to-tight-arc snaps (`0` → `1/R`) | Chase camera lurches sideways on corner entry and exit | Flank tight arcs (`R < 120 m`) with compound easement arcs (`R_ease >= 1.8 × R`) |
| Uniformly spaced straights (`CV < 0.25`) | Metronomic cadence kills the sense of organic terrain | Vary straight lengths organically within biome caps |
| Steep drops (`< −7%`) straight into tight bends (`R < 55 m`) | Unnatural blind plunge at 70+ km/h; indoor trainers have no brakes | Ease descent grade over `>= 60 m` before any tight corner |
| Uniform-metre landmark pacing | Feels sparse on climbs (5+ min gaps) and cramped on descents | Pace visual beats by simulated 200 W ride-time (`45–90 s` apart) |
| Knife-edge summits (`+9%` straight into `−9%`) | Robs the climber of arrival and recovery | Hold `>= 80 m` of crest/saddle breather (`|grade| <= 3%`) with a vista or landmark |

## Track shape rules (anti-robot geometry)

### 1. Mixed turn signs (`turn-balance`)

Every closed road course (except an explicit velodrome or oval track) must mix
left and right turns so the route weaves organically with the terrain.

- **Design target:** at least `25%` of total horizontal turning angle in the
  minority sign (`min(left_deg, right_deg) / (left_deg + right_deg) >= 0.25`).
- **Linter gate (`turn-balance`):** `< 10%` is an **Error** (single-sign convex
  polygon); `< 22%` is a **Warning**. The linter's `L` and `R` labels are
  swapped compared with the rider's view ([coordinates.md](coordinates.md)).

### 2. Straight-length diversity & biome caps (`straight-diversity`)

Contiguous straight runs (merging consecutive `line` segments, including across
the start/finish line on closed loops) must vary in length and respect biome
character.

| Biome / Theme | Design cap | Linter cap | Notes |
| --- | --- | --- | --- |
| Alpine (`alpine`) | `<= 900 m` | `950 m` | Mountain roads hug contours; long straights belong only to valley approaches |
| Rolling / Hills (other themes) | `<= 1,400 m` | `1,500 m` | Sweeping countryside connectors |
| Desert / Farmland (`desert`, `farmland`) | `<= 2,500 m` | `2,500 m` | Open plains; `mood == "solitary"` relaxes max-straight to advisory Warning |

- **Diversity target:** straight-length coefficient of variation `CV = σ / μ >= 0.25`.
- **Linter gate (`straight-diversity`):** `CV < 0.20` (with `>= 4` straights) is
  a **Warning**. Exceeding the biome cap is a **Warning** (and an **Error**
  above `2.5 × cap` on non-solitary courses).

### 3. No parallel switchback combs (`anti-comb`)

Switchbacks are mountain spice, not filler. Never build a ladder of four or
more identical alternating hairpins stacked like comb teeth.

- **Rule:** no `>= 4` consecutive alternating large reversals (`>= 135°` each)
  whose intervening legs stay parallel within `±5°` (`±6°` in the linter) and
  whose radii vary by `< 10%`.
- **Do instead:** group at most 2–3 hairpins with varied radii, angles, and
  leg lengths, then break the climb with a long contour traverse, a panoramic
  balcony, or a bridge crossing.
- **Linter gate (`anti-comb`):** `>= 4` parallel uniform hairpins is an
  **Error**; `3` is a **Warning**.

### 4. Corner smoothness & compound easements (`corner-easement`)

Pure circular arcs jump instantaneously from curvature `0` on a straight to
`1 / R` at the tangent point. On tight bends this causes a visible chase-camera
snap and a jarring rider lean transition.

- **Design target:** any tight arc with `R < 120 m` should be flanked on entry
  and exit by an easement arc of the same turn sign with `R_ease >= 1.8 × R`
  (and `R_ease <= 400 m`), forming a 3-piece compound curve
  (`R_ease → R_tight → R_ease`).
- **Linter gate (`corner-easement`):** jumping directly from a straight (or an
  arc with `R > 400 m` or opposite sign) into an arc with `R < 100 m` and sweep
  `>= 35°` is a **Warning**.

## Grade and physics coupling rules

### 1. Hairpin breathers (`grade-curvature`)

Real alpine hairpins widen and flatten slightly around the outside curve so
riders can stand, shift, and carry momentum through the turn.

- **Design target:** ease uphill grade by `2–4` percentage points through any
  tight uphill bend (`R < 75 m`, sweep `>= 90°`) relative to its approach pitch.
- **Linter gate (`grade-curvature`):** an uphill bend (`approach > 3%`,
  `R < 75 m`, sweep `>= 90°`) whose apex grade is not at least `1.0` percentage
  point gentler than its `80 m` approach is a **Warning**.

### 2. Safe fast descents (`grade-curvature`)

Indoor smart trainers have no brakes; the bike model rolls up to `80 km/h` on
steep drops. Plunging straight into a tight bend feels reckless and breaks
visual flow.

- **Rule:** never enter a tight corner (`R < 55 m`) at a descent grade steeper
  than `−7.0%`. Insert at least a `60 m` easing lead-in before the tangent point
  so entry and apex stay at `−7.0%` or gentler.
- **Linter gate (`grade-curvature`):** entering or riding a corner with
  `R < 55 m` steeper than `−7.0%` is an **Error**.

### 3. Varied climb signatures

Do not stamp one constant-grade ramp onto every climb. Pick a distinct
signature per climb (or per act) and vary across courses:

| Archetype | Shape | Feel |
| --- | --- | --- |
| **Progressive ramp** | `5% → 7% → 9% → 11%` | Builds tension steadily toward the summit |
| **Staircase** | Steep pitches (`8–10%`) broken by `2–3%` balcony breathers | Rewards pacing; creates natural sightline vistas |
| **False flat + wall** | Long `2–3%` valley grind into a sharp `10–12%` kicker | Dramatic contrast and clear visual climax |
| **Punchy rollers** | Short `150–400 m` rises (`6–9%`) with fast recoveries | Keeps cadence and shifting active |
| **Steady tempo** | Sustained `4–6%` rhythmic climb with subtle `±1%` undulations | Classic endurance rhythm |

### 4. Crossings and bridges (`crossing-deck`)

Bridges and viaducts must read as engineered horizontal structures, not
twisted ramps. Model sizes are in [bridges.md](bridges.md).

- **Design target:** place every `Crossing` on a straight segment (or very
  gentle curve `R > 300 m`) with `|grade| <= 3.5%` across the entire deck span
  and `>= 40 m` straight margin to adjacent arcs where possible.
- **Linter gate (`crossing-deck`):** any crossing with `|grade| > 3.5%` or
  sitting on a curve with `R < 200 m` is an **Error**.
- **Landscape under the deck:** the river, creek, or crevasse the bridge
  crosses is authored as a world feature first. Continue the watercourse or
  gorge upstream and downstream until it leaves the chase-camera sight of the
  road, joins a lake, or reaches the world edge. Do not start and stop the
  channel at the abutments. A crevasse keeps its full open mouth, run, and
  close; the deck only spans it. Water does not flow uphill: pick a high
  inlet or source and author `water_y` so it never increases downstream. A
  `water_table_y` lake is one flat surface—inlets join at or above it,
  outlets leave at or below it. Cross hills by cutting the channel to stay at
  or below the upstream water surface, not by climbing the ribbon; culverts
  and tunnels are allowed only when the water exits no higher than it
  entered. Bank clamp per point is not enough unless the resolved ribbon
  stays monotonically non-increasing downstream.
- **Linter gate (`river-span`):** **Error** when the road centreline walks
  wet (lateral distance to an authored `rivers` centreline within half of
  `width_m`) and no touching run of `crossings` covers that wet interval on
  the lap. Abutting crossings merge into one deck. The deck should also carry
  about `0.5 m` past each wet end when the lap leaves room (coarse 1 m wet
  samples tolerate a little slack for existing village creek abutments).
  Gorge viaducts with no river under them stay legal; a crossing without a
  river is allowed.
- **Linter gate (`crossing-mesh`):** **Error** when a crossing length cannot
  be realized with native bridge meshes: short `stone-arch` decks tile from
  fixed `11.6 m` full arches and `5.8 m` half arches at scale `1.0` with at
  least `0.6 m` overlap between pieces; `stone-arch` becomes viaduct at
  `length_m >= 26` or `drop_m >= 12`, plus `viaduct`, `covered-wood`, and
  `iron-truss`, scale uniform length against native spans `44 m`, `18 m`, and
  `32 m` with clamp `0.75`–`1.45` so placed mesh length matches
  `length_m`.

### 5. Start and finish straight (`start-flat`)

Riders spawn stopped at distance `0` and sprint through the finish arch on
subsequent laps.

- **Rule:** on closed loops, maintain at least `150 m` of contiguous flat road
  (`|grade| <= 0.5%`) straddling distance `0` (combining the approach into the
  finish line and the launch out of the start arch).
- **Linter gate (`start-flat`):** `< 150 m` flat straddling `0 m` on a closed
  loop is an **Error**.

### 6. Pinned landmark ids (`landmark-id`)

Pinned `landmarks[].id` values must match a kit id or alias under
`godot/kits/`.

- **Linter gate (`landmark-id`):** an unknown pinned id is a **Warning**;
  `./x course-check --strict` treats warnings as failures.

### 7. Road occupancy (`road-earth`, `road-model`)

After centreline geometry lint, `./x course-check` bakes the closed-course
terrain field and planned scatter, landmarks, and horizon massifs. Each
finding names the nearest centreline metre (`distance_m`) so a follow-up
edit can target that stretch.

- **Linter gate (`road-earth`):** **Error** when `Field::height` at the
  carriageway centre or either paved edge (`±2.4 m`) rises more than about
  `0.15 m` above the banked riding surface. Tunnel gallery interiors and
  portal holes (`Field::in_terrain_hole`) are skipped so roofs and mouths do
  not false-fail; ground below a bridge deck is allowed, earth above the deck
  is not.
- **Linter gate (`road-model`):** **Error** when a placed model (landmark kit
  prop, scatter instance, or horizon hero core) overlaps the paved carriageway
  (`±2.4 m`). Landmark keep-out disks and scatter footprints beside the road
  do not fail by themselves; the linter walks kit props and ops in world space.
  Spanning props the rider passes through (start/finish arch, sandstone arch,
  bridges, galleries) stay allowed. Distant horizon massifs use a conservative
  rocky core, not the full manifest skirt.
- **Linter gate (`scatter-altitude`):** **Error** when a sampled ride
  elevation sits outside every roadside scatter altitude band on the
  course theme. Distant clump layers (`min_road_m >= 80 m`) do not count
  as roadside cover. The check is cheap: it walks centreline elevation
  and does not bake terrain.

## Course logic and narrative acts

Every course `>= 5 km` must be planned as a **3-to-6 act journey** rather than
an undifferentiated loop:

| Act | Role | Framing & mechanics |
| --- | --- | --- |
| **1. Start / Sightline** | Establish biome, flat launch, immediate distant weenie | Village, arch, or trailhead; early sprint or bridge within `60 s` |
| **2. Approach** | Build rhythm and compress the corridor | Flowing river bends, forest entry, rising false flat |
| **3. Climax / Climb** | Sustained effort with micro-goals | Staircase pitches, viaduct balconies, 1–2 signature hairpins, summit kick |
| **4. Crest / Reward** | Earned release and panoramic view | Saddle breather, refuge hut or monument, rolling ridge traverse |
| **5. Descent / Release** | High-speed flow and visual sweep | Fast canyon sweepers, terraced overlooks, eased horseshoes |
| **6. Finish** | Valley return and closing effort | Open meadow straightaway, final sightline to the start/finish arch |

Short courses (`5–10 km`) may compress into 3–4 acts (Launch → Feature →
Release → Finish). For every act, explicitly budget:

- **Enclosure zones:** where compression tunnels (gorges, tree walls, rock
  cuts) open into balconies and meadows.
- **Hero landmarks:** 1 pinned landmark per act placed in the forward sightline.
- **Named segments & micro-goals:** sprint flat, lower/upper climb segments,
  bridges, breathers, and summit kicks so no 5-minute block lacks an objective.

## Observer and ride-time pacing rules

### 1. Ride-time beat cadence (`ride-time-pacing`)

Visual beats—grade shifts (`>= 2.5` percentage points over `120 m`),
significant bends (`>= 35°` heading change over `150 m`), crossings, surface
changes, and hero landmarks—must be paced by **simulated 200 W ride-time**, not
uniform metres.

- **Design target:** `45–90 s` between beats. Maximum dead stretch `<= 90 s` on
  standard courses, `<= 120 s` on solitary/desert highway courses.
- **Linter gate (`ride-time-pacing`):** simulates a 200 W default `RiderProfile`
  over one lap. On standard courses, a dead stretch `> 120 s` is a **Warning**
  and `> 180 s` is an **Error**. On `mood == "solitary"` courses, thresholds
  relax to `> 150 s` (**Warning**) and `> 240 s` (**Error**).

### 2. Forward-cone landmark staging

At ride speed, props far off the beam fly past unnoticed. Stage hero landmarks
inside the rider's **`±25°` forward cone** while still honouring the
road-corridor clearance rule (`>= 7.5 m + footprint_radius_m * scale` from the
centreline; see [art-direction.md](art-direction.md)):

- **Outside of bends:** dead-ahead as the rider approaches the apex.
- **Just below crests:** silhouette breaks the skyline before the ridge opens.
- **Off straights:** `12–28 m` laterally off the centreline so the landmark
  grows steadily in perspective without blocking the road.

### 3. Open outsides, anchored insides

On elevated hillside bends, keep the **outside** (downhill drop side) open for
valley views and stacked-road panoramas. Anchor rock cuts, retaining walls,
talus, and dense conifers on the **inside** (uphill cut side).

### 4. Visual stacking and plan clearance (`visual-stacking`)

Roads must never pinch into neighbouring legs, and hillside terraces need clear
vertical separation so the upper road reads cleanly above the lower road.

- **Minimum plan clearance:** `>= 25 m` horizontal separation between any two
  points more than `200 m` apart along the centreline (**Error** below `25 m`),
  except intentional grade-separated crossings (`>= 10 m` vertical separation
  with the lower leg inside a `rock-tunnel` gallery or the upper leg on a
  bridge/viaduct `crossing`).
- **Terraced climb stacking:** on climbing courses (`total_ascent_m > 150 m`),
  whenever two distinct legs (`> 400 m` apart along-track) pass within `120 m`
  horizontally, maintain `>= 25 m` vertical separation (linter **Warning**
  below `20 m`) so the upper leg forms a clean overlook rather than a flat
  side-by-side collision.

### 5. Earned crest payoff (`climb-crest-payoff`)

Every sustained climb (`> 120 m` net elevation gain) must reward the effort
with a readable summit before plunging into the descent.

- **Design target:** `>= 80 m` of crest/saddle breather (`|grade| <= 3.0%`)
  paired with a vista opening, pass sign, or hero landmark.
- **Linter gate (`climb-crest-payoff`):** a sustained climb (`> 120 m` net
  gain) with `< 60 m` of `|grade| <= 3.0%` crest before dropping steeper than
  `−4.0%` is a **Warning**.

### 6. Roadside furniture restraint (never wall off open roads)

Most of a scenic cycling road should breathe naturally right up to the gravel
shoulder — grass, alpine wildflowers, mossy rocks, pines, and snow drifts belong
directly beside the road without continuous barriers.

- **Default to `"furniture": "none"`** across open meadows, forest corridors,
  and normal climbs/descents.
- **Keep walls and fences brief and single-sided:** reserve `"parapet"` and
  `"stone-wall"` for short (~100–250 m), **one-sided** cliff overlooks, hairpin
  terraces, or village/chapel masonry accents (`open-left` / `open-right`), and
  `"wood-fence"` for short single-sided pastoral runs beside barns or meadows.
  Use `"pass-bollards"` and `"timber-rail"` the same way — brief (~100–280 m),
  one-sided Swiss pass markers (`pp_pass_bollards`) or hewn timber drop rails
  (`pp_timber_guardrail`) on exposed outer bends, never kilometre-long runs.
  `"parapet"` on alpine themes spawns `pp_alpine_parapet`, not legacy mesh props.
  Never line both sides of multi-kilometre road stretches with continuous fences
  or stone walls.
- **High-alpine snow zones:** prefer airy `"snow-poles"` along exposed snow
  bends, and keep `"snow-fence"` to brief one-sided windward drift cuts.

## Mandatory review gate

Show the user an early draft of a new or reshaped route before this gate
([`.cursor/rules/do-the-work.mdc`](../.cursor/rules/do-the-work.mdc)).

No new or edited route is complete until every step below passes. A missing engine primitive needs an engine slice (C1–C8 or world X/W) before course-pack Rust edits. Reviewers ask whether that slice exists; see [course-isolation.md](course-isolation.md) C9.

| Step | Command | Gate |
| --- | --- | --- |
| Course linter | `./x course-check <route.json>` | **Zero errors.** Every warning either fixed or explicitly justified (e.g. intentional solitary highway) |
| Review sheet (SVGs + JSON) | `./x course-check --report-dir <dir> <route.json>` | Generates `<slug>-map.svg` (grade-coloured plan view with crossings, landmarks, zones, and numbered tour stops), `<slug>-profile.svg` (elevation + 200 W ride-time axis, named segments, and dead-stretch highlights), `<slug>-metrics.json`, and `<slug>-stops.txt` |
| Built-in check | `./x course-check --built-in` | Confirms built-in routes still report expected metrics (add `--report-dir target/course-review` to emit sheets for all built-ins) |
| Strict CI check (new routes) | `./x course-check --strict <route.json>` | Clean zero-error, zero-warning pass for new flagship routes |
| Crate checks | `CRATE=pp-course ./x typecheck && CRATE=pp-course ./x lint && CRATE=pp-course ./x test` | Clean |
| Course tour shots | `./x course-shots <course> [dir]` | Emits the full Review Sheet plus 6 deterministic 1280×800 PNGs (`01-start` through `06-aerial-overview`) into `target/shots/course-tour/<slug>/` (or `[dir]`). Accepts `penguin_pass`, `lonely_road`, any route id under `godot/routes/`, or an external `path/to/route.json` (temporarily staged for Godot and cleaned up on exit). Still captures shots when the linter reports findings so issues can be inspected visually. The six tour stops alone do **not** gate river length—also capture dedicated helicopter frames looking **left and right** of every bridge (and a village/bridge aerial where a creek meets town). Write PNGs under repo `target/shots/` (Flatpak Godot cannot write `/tmp`). Rebuild the GDExtension after regenerating built-in `route.json` (`include_str!`). |
| Smoke visual suite | `./x shots` | Verifies general alpine, gravel, and desert scenes in `target/shots/verify/` |

### Pre-merge checklist

1. **Plan silhouette:** reads organically from top-down; mixed left/right turns;
   no comb ladders; no accidental pinch points. The `./x course-check` map is
   mirrored ([coordinates.md](coordinates.md)).
2. **Elevation profile:** varied climb pitches; flat start/finish; flat
   crossing decks; earned crest breathers; balanced closed-loop elevation.
3. **Ride-time pacing:** 200 W simulation shows lively visual beats across
   climbs, crests, and descents with no long dead tunnels.
4. **In-saddle shots:** compression → release contrast reads clearly, hero
   landmarks enter the `±25°` forward cone, outsides of elevated bends stay
   open, and no prop encroaches on the road corridor.
5. **Roster distinctness & biome coherence:** planform silhouette, elevation
   archetype, and act order differ clearly from existing built-in courses;
   crowds (`CrowdClimate`), vegetation, furniture, and audio match the biome.
6. **Post-build retrospective:** append new engine, terrain, asset, and layout
   lessons to [course-lessons.md](course-lessons.md) before closing the build.

## Geometry backlog (post-ship)

Shipped courses already use compound easements and the organic blueprint
generator ([route-generator.md](route-generator.md)). These optional upgrades
stay open if biarcs ever need higher-order continuity or roadside width should
vary by zone:

- **Clothoid / cubic spline segments** in `pp-course` as an optional native
  segment type when compound easements are not enough.
- **Variable road width** — optional `width_m` per `CourseZone` (today every
  zone uses the default paved width).
