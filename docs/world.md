# World ground

Biome palettes, sky and haze rules, and the transition off photoreal textures
are in [art-direction.md](art-direction.md).

The ride stands on one height function, `Field::height`. Within 96 m of the
centreline that is the exact relief formula, so the road bed and its banks are
not a coarse grid. On a trail course, chunk quads near the centreline split to
1 m and drop just under the ribbon; the trail ribbon uses a gently crowned flat
tread whose outer skirt tucks into the sunk grass bed without a deep trench.
`Field::height` itself stays the bank-top bed. Road courses are unchanged. Past 192 m it is a baked sample of the same formula. The
fade between them depends only on position.

Corridor chunks cover the road. Outside them there is one far mesh: a 64 m
grid out to about 1.2 km past the course, then a 256 m grid out to about 5.6
km. Cells that sit wholly inside a corridor chunk are left out. Where a finer
edge meets a coarser one, the in-between vertices lie on the coarse edge.
Every open edge has a skirt that drops 40 m, so a gap cannot show sky.

The terrain shader (`diffuse_burley, specular_disabled`) renders matte
colour-graded slopes driven by each theme's biome layer colours instead of tiled
photo ground textures. Terrain chunk vertices encode `[road_dist_m, concavity]`
in `UV` (`build_chunk_mesh` uses an O(1) `64.0 m` fast path on coarse chunks
`cell > 8 m` and computes `concavity` directly from the chunk's height grid).
Across all biomes, large-scale drifting cloud shadows scroll gently over the
landscape (`TIME`), while distance-faded painterly detail and world-space normal
perturbation (`near_detail` `18–110 m`, `mid_detail` `60–280 m`) add tactile
relief without 800p shimmer:
- **Alpine:** a 4-tone ecological meadow palette (sunlit clover, shaded
  sage/fern pockets, dry ochre convex knolls, damp mossy concave hollows) with
  subtle painterly wildflower washes on flat sunny meadows, multi-scale turf
  grain and micro-normals, carved steep rock strata normals, and canopy-matched
  far forest floors (`95–230 m`).
- **Farmland:** brick-staggered organic `190 × 250 m` plots cycling through 6
  crop states (golden wheat, pale stubble, dark plowed chocolate loam, emerald
  alfalfa, sage pasture, and ochre oat/barley) with normal-shaded plow furrows,
  broad combine harvester tracks, and mossy hedgerow ditches (`~5.5 m`).
- **Snow:** anisotropic wind-carved sastrugi ripples (warm cream crests vs cool
  glacial-blue troughs and hollows) with wind-scoured granite peeking through
  convex and steep crests.
- **Roadside verge:** an organic noise-warped earth/gravel/slush verge
  (`2.6–5.4 m`, warped `±1.5 m` from `UV.x` with patchy tuft breakup) that
  dissolves seamlessly into pulled-in roadside grass, wildflowers, and wheat
  (`farmland.json` wheat starts at `5.8 m`).

Two-stage *Firewatch*-style atmospheric
haze (`ridge_haze_start = 240 m`, `ridge_haze_end = 2000 m`,
`ridge_haze_strength = 0.42`) steps midground ridges back into the fog mist
colour, lifts deep valleys below the rider with subtle altitude-grounded mist,
and melts the outer reach into the sky horizon. The paved road ribbon uses a
6-vertex cross-section that keeps the 4.8 m carriageway flat while sloping its
outer gravel shoulders smoothly down to bury below the `-0.22 m` terrain bed
and fading its verge (`depth_prepass_alpha`) right around ground contact, so
rider shadows cross the shoulder continuously with no floating step. At every
bridge and viaduct crossing, `plan_road_runs` terminates the approach and exit
ribbons with exact flush endpoints plus a `0.28 m` under-deck tuck (`-2.5 cm`)
so no daylight or water seam can open between the asphalt and deck. On
`CourseKind::Road` routes, `surfaces` spans paint
the same 7.2 m ribbon directly: `cobblestones-hard` / `cobblestones-soft` and
`brick-road` use a 4.8 m textured carriageway with granite kerbs and gravel
shoulders; `gravel` and `off-road` fill the full tread with the matching
CC0 stylized textures from `godot/assets/penguin-pass/textures/road_*.png`.
Smooth pavement and gaps without a span still use the asphalt shader.
On smooth asphalt only, `smoothed_road_bank_rad` tilts the ribbon cross-section
from boxed `signed_curvature_at` samples (faded to level within 16 m of bridge
crossings and 12 m of overhead galleries). Tyre contact, bots, and the ribbon
share the same bank height (`road_bank_tyre_dy`). Speed-coupled corner lean uses
`road_corner_lean_rad` with a ~0.18 s curvature filter on the rider; the chase
camera rolls via `chase_corner_roll_rad` and clamps height to 3.85 m under gallery
roofs. Authored `galleries` tile CC0 `pp_avalanche_gallery_bay` modules (open-side
yaw for valley colonnades) or `pp_rock_tunnel_portal` / `pp_rock_tunnel_bay` chains;
scatter, guardrails, and kilometre posts skip the covered corridor.
`CourseKind::Trail` routes use dedicated CC0 singletrack textures
(`godot/assets/penguin-pass/textures/trail_gravel.png` and `trail_dirt.png`,
`tile_m` 2.0 m and 2.2 m) with single-line centre wear and noise-feathered verge
edges, distinct from the 7.2 m `road_gravel` and `road_dirt` road textures.

A course crossing cuts the ground under its span down to the deck drop. The
notch sits centred under the bridge along terrain-driven flow (42 m samples on
each side of the road pick the downhill direction, outside the crossing cut).
Its longitudinal `half_length_m` is inset cleanly inside the solid masonry
abutments / viaduct end piers (keeping the full barrel arches open while
preventing the 4 m terrain grid from sloping into a pit outside the bridge
approach), spanning 16.8 m across
the flow (8.4 m each side, clearing only the creek under the arch and each
culvert mouth), with compact 3.8 m side blends and no basin pads. The floor
sits 4 cm below the riverbed props so meadow grass does not poke through the
water kit. Along that flow the game snaps `pp_creek_tunnel` → `pp_creek`
(under the arch) → `pp_creek_tunnel`: the stream emerges from a hillside
stone-arch culvert, flows under the bridge, and disappears into a matching
culvert on the meadow bank without carving or uplifting a broad pond shelf.
Scatter exclusions keep trees and rocks out of both culvert mouths.

Trees are the real models all the way out to the theme's visibility distance,
about 400 m, and they fade into the fog. In `alpine.json`, vegetation follows
four altitude zones: valley broadleafs (`pp_broadleaf_1..5`), flowering shrubs,
ferns, and wildflowers from `-40` to `290 m`; an intermixed broadleaf + pine
transition (`110–290 m`); pure conifers (`pp_pine_1..8`) and alpine shrubs up
to the treeline (`560 m` / `710 m` subalpine krummholz); and treeless granite
cliffs, crags, scree, and snow (`snow_line_m = 580 m`) above the treeline.
Individual hero trees taper organically out to `160–175 m`, while ultra-light
multi-tree **distant forest clumps** (`pp_forest_clump_broadleaf_a` out to
`560 m`, `pp_forest_clump_pine_a`/`b` out to `620 m`, visibility `1,200–1,400 m`
with a `180 m` fade margin) overlap from `125 m` onward across the broader
distant scatter scan (`visit_chunks` up to `640 m`) so wooded hillsides stay
densely vegetated without a hard tree cutoff line. Midground granite cliff ribs
(`pp_cliff_granite_a`/`b`) extend to `260 m` (`900 m` visibility with a `160 m`
fade margin) to punctuate steep alpine slopes, and `farmland.json` scatters
sparse distant broadleaf woodlots (`pp_forest_clump_broadleaf_a`) out to
`520 m`. Scatter props do not cast shadows: shadowing the near trees tripled
the frame time on the start straight. For `tree` layers whose road-distance span
exceeds `30 m`, `pp_view::scatter::plan_chunk` applies a deterministic
noise-warped organic outer taper over the outer 35% of the span (shifting the
effective edge by `±18%` with ~90 m world-space grove noise) so forest tongues
and meadow clearings replace hard parallel tree cutoffs while `min_road_m`
stays strictly enforced. Past 120 m from the road, about two in five near-road
individual trees are left out so the outer hillside stays a forest without
filling the view with trunks; distant clump layers (`min_road_m >= 80 m`) keep
their calibrated density cleanly across the transition. Landmark footprints and
the sight corridor still clear trees.

Automatic outside-of-bend vista clearing (`pp_view::scatter::VistaWindow` and
`keeps_vista_open`) clears ~85% of `tree` instances on the outside hemisphere
(`95 m` radius) of elevated mountain bends (`elev >= 140 m`, heading change
`>= 32°` over `100 m`) while preserving low grass, wildflowers, bushes, rocks,
and inside-of-bend forest. `Field` also derives automatic bend-driven sidehill
enclosure from smoothed centerline curvature (~160 m Hann window, capped at
`±0.65` bias) so roads naturally wrap around inside mountain spurs with open
outside valley views, paired with gentle low-frequency valley-bowl framing in
`pp_view::relief::compose_directed` (`45–260 m`) so undirected roads do not
drop off on both shoulders like a raised causeway. Authored `CourseZone` spans
(`course.zones()`) drive both terrain and scatter: `Field::set_course_zones(course)`
gives explicit `cut_side` (`left`, `right`, `both`) overrides full priority
over automatic curvature bias with smooth ~50 m transitions,
while `keeps_zone_scatter` honours `scatter_density` (deterministic thinning
when `< 1.0`) and `enclosure` (`open-left` / `open-right` clear trees on the
open drop side, `village-lane` pushes tall trees outside `16 m`, and
`forest-tunnel` preserves full near-road forest density without vista thinning).

Landmarks that pass a look at the rider's-eye frames are placed from original
CC0 `penguin-pass` models (`pp_*`). `pp_world::place_landmarks` places authored
`PinnedLandmark`s (`course.landmarks_in_travel_order()`, supporting `left`,
`right`, `vista`, `span`, and `parallel_to_road`) first, then paces auto-placed
landmarks by simulated 200 W ride-time (`MIN_BEAT_GAP_S = 55 s` with a hard
`MIN_SPATIAL_GAP_M = 160 m` spatial floor, filling long courses `> 8 km` toward
~`75 s` cadence up to `MAX_AUTO_LANDMARKS = 14` with per-id repeat caps of 1
for large footprints `>= 30 m`, 2 for medium `>= 12 m`, and 3 for small props,
so climbs cluster closer in metres than fast descents without over-repeating
villages or pastures).
Theme JSON `"landmarks"` entries override defaults (honouring `enabled`,
`rarity`, `road_m`, `footprint_m`, `site`, and `spans_road`, falling back to
built-in theme defaults when a theme file has no enabled entries), and `seed`
deterministically varies candidate choice and rolls `rarity`. When a course
pins `"village"` or `"hut"`, the legacy Penguin Pass fallback hooks step aside
so the authored site is never duplicated. Every non-spanning landmark child prop
enforces a hard world-space road-corridor clearance rule in `landmarks.rs`:
`road_segment_distance(wx, wz) >= 7.5 m + footprint_radius_m * scale` (`4.5 m`
ribbon half-width + `3.0 m` verge margin) and snaps its Y elevation to
`field.height(wx, wz)`. Pastures, meadows, barns, and hay yards use wooden
fences (`pp_fence` + `pp_fence_post`), while village lanes and stone courtyards
use `pp_stone_wall`. Alpine meadows/herds (`animals`, `meadow`, `herd`) and
farmland pastures, barns, farmsteads, and hay yards spawn live animated herds
(`pp_world::Herd` driving `PastureHerd` nodes with `pp_cow_holstein`,
`pp_cow_brown`, `pp_sheep`, and `pp_pig`) that graze, wander within obstacle-free
walkable pasture bounds, follow the terrain slope, and look toward passing
riders while distance-culling ticks beyond 165 m. Roadside cheering fan crowds
(`pp_world::Crowd` driving `CrowdGroup` nodes across ten spectator archetypes:
`pp_fan_alpine`, `pp_fan_jersey`, `pp_fan_hiker`, `pp_fan_winter`,
`pp_fan_casual`, `pp_fan_photographer`, `pp_fan_villager`, `pp_fan_kid`,
`pp_fan_cyclist_offbike`, and `pp_fan_tourist`) line the
start/finish arch, segment finish arches, village lanes, and sprinkled roadside
cheer pockets along climbs and crests, waving, clapping, and tracking passing
riders while distance-culling ticks beyond 165 m. A vista sits ahead of a bend, on the outside, past the
apex. A roadside site is 13 to 26 m from the centreline. A crest site is what
the road climbs toward. Something that spans the road (`arch` in desert) stands
on the centreline, past the first 700 m, so the rider goes through it. Trees,
rocks, and tall grass stay out of each footprint plus an 8 m margin, and trees
are thinned along the sight line from the reveal point.

Alpine courses ring the route with a strictly exterior annular base horizon
range (`128 × 24` ridged multi-frequency arêtes with slope-aware slate granite
and high-elevation snow vertex colours across `r = bound_r + 520 m .. bound_r +
2,250 m`, zero vertices inside the course bounding radius), crowned by **two
overlapping depth rings of sculpted Blender hero alpine massifs**
(`pp_massif_horn`, `pp_massif_ridge`, `pp_massif_wall`, and `pp_massif_cirque`,
19 massifs total): an inner foothill/wall ring (`r ≈ bound_r + 680 .. 1,150 m`,
heights `~600–950 m`) and a towering outer alpine spire ring (`r ≈ bound_r +
1,450 .. 2,350 m`, heights `~1,000–1,650 m`) that naturally step back into cool
slate atmospheric fog. `pp_mount_penguin` sits on the rim facing back toward
the valley start (aligned with `course.horizon_bearing_rad()` when authored, or
the start sightline otherwise; `horizon_anchor` also honours
`horizon_bearing_rad()` on non-alpine themes), with a clear `±0.24 rad` angular
corridor kept open on both massif rings while flanking horns and ridges frame
its silhouette. Long or tall bridge crossings spawn `pp_viaduct` pitched to
match the crossing's start-to-end road grade with a deep gorge notch and open
`pp_creek` chain below; short valley spans keep `pp_bridge` with stone culverts.
The desert horizon keeps the sandstone mesa and adds a dark cone
with a crater, a leaning smoke column, and a warm rim. Neither has to be in
view from the summit.

Time of day and weather live in `pp_world`. `hour_at(time, ride_seconds)`
maps [`TimeOfDay::Auto`] (the default) onto a full 24-hour solar day every
30 minutes of ride time, starting at 08:00, and maps Dawn, Day, Sunset, and
Night onto fixed hours. During `Auto`, the Moon advances on its own inclined
synodic cycle (`LUNAR_SYNODIC_DAYS = 8` solar days, `DEFAULT_MOON_PHASE = 0.38`),
so the Sun and Moon rise, arc, and set in world celestial coordinates rather
than staying locked opposite each other or shifting with the rider's heading.
`resolve_weather` keeps a chosen concrete weather, or walks [`Weather::Auto`]
through eight stages every six minutes of ride time (clear, heavy clouds, rain,
light clouds, medium cloud cover, snow, fog, then light clouds again), blending
across the last part of each step. The course seed rotates where the cycle
starts. `atmosphere_at_lunar(theme, hour, weather, moon_phase)` and
`atmosphere_at(theme, hour, weather)` (which uses `DEFAULT_MOON_PHASE`) return
sun and moon elevation and azimuth, lunar phase and illumination, procedural
gradient sky colours (all built-in themes use `"panorama": "none"`), fog, ambient
shadow tint, stylized cloud lit and shadow colours, volumetric
[`cloud_coverage`], [`cloud_density`], and [`cloud_wind_mps`] (world-space wind
in m/s, east and north), valley mist strength ([`valley_cloud_opacity`]), stars,
precipitation, wetness, snow cover, rainbow strength, headlight, and cool
directional moonlight energy (`moon_energy`) when the Sun is below the horizon
and the Moon is up. Fog uses dense mountain mist (`fog_density = 0.0022`) and
raises valley mist layers.
`ride_atmosphere` does all three and raises a post-rain rainbow during daylight
as `Auto` clears out of rain. Noon on a clear day is the theme's current look.
Snow on the desert theme is dust (with zero snow cover); on alpine and farmland
themes, snow falls around the rider and dusts flatter terrain slopes and road
shoulders while keeping the central riding lanes clear.
The `Atmosphere` node under the world applies that state to world-space
directional lighting: a glowing Sun disc and atmospheric corona, a procedural
lunar sphere and halo whose lit terminator and phase track the real Sun
direction, a full-sky rotating starfield (`MultiMeshInstance3D`) that wheels
around the celestial pole, and soft directional moonlight at night. It follows
the rider horizontally for sky, fog, terrain haze, and snow cover. High clouds
are an upper-hemisphere raymarched volumetric dome (`Clouds`, 12.5 km radius)
instead of a spinning ring of faceted meshes. A per-session [`cloud_seed`] from
wall-clock time picks the macro cloud shapes; [`cloud_wind_mps`] drives linear
travel with gentle rider XZ parallax, and shown coverage and density ease toward
each weather target. The shader uses 4-octave 3D fBm macro shapes with 3-octave
billow erosion, 16-step raymarching with interleaved gradient noise jitter,
three-sample directional Beer-Powder self-shadowing, Henyey-Greenstein backlit
silver lining, and a rose-gold underside bounce when the sun is low. Soft
feathered valley mist wisps (`CloudWisps`) drift in a wrapped box at the valley
deck elevation (about 445 m on high passes, scaled down on short low courses)
and appear only when [`valley_cloud_opacity`] is above 0.35. An antisolar
post-rain rainbow arch (triggered both by `Auto` after rain and when switching
manually out of rain during daylight) sits beside road wetness and snow
shoulders, a headlight, and the precipitation quads. `Atmosphere::default_atmosphere()` is clear alpine
noon, and the world build applies clear noon for whichever theme is loaded.

[`TimeOfDay::Auto`]: ../crates/pp-world/src/atmosphere.rs
[`Weather::Auto`]: ../crates/pp-world/src/atmosphere.rs
[`cloud_coverage`]: ../crates/pp-world/src/atmosphere.rs
[`cloud_density`]: ../crates/pp-world/src/atmosphere.rs
[`cloud_wind_mps`]: ../crates/pp-world/src/atmosphere.rs
[`valley_cloud_opacity`]: ../crates/pp-world/src/atmosphere.rs
[`cloud_seed`]: ../crates/pp-godot/src/world/atmosphere.rs
