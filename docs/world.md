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

The terrain shader renders matte colour-graded slopes driven by each theme's
biome layer colours (meadow, forest, rock, and snow in alpine; sand and
sandstone strata in desert; patchwork wheat, stubble, and pasture in farmland)
with broad low-frequency painterly macro variation instead of tiled photo
ground textures. Two-stage atmospheric haze steps midground ridges back into
the fog mist colour and melts the outer reach into the sky horizon. The paved
road ribbon fades its outer gravel verge to transparent (`depth_prepass_alpha`)
over the flat road bed so the shoulder blends directly into whatever ground
material lies underneath.

A course crossing cuts the ground under its span down to the deck drop. The
notch sits centred under the bridge along terrain-driven flow (42 m samples on
each side of the road pick the downhill direction, outside the crossing cut).
It stays flat for the full bridge half-length along the road and 16.8 m across
the flow (8.4 m each side, clearing only the creek under the arch and each
culvert mouth), with compact 3.8 m side blends and no basin pads. The floor
sits 4 cm below the riverbed props so meadow grass does not poke through the
water kit. Along that flow the game snaps `pp_creek_tunnel` → `pp_creek`
(under the arch) → `pp_creek_tunnel`: the stream emerges from a hillside
stone-arch culvert, flows under the bridge, and disappears into a matching
culvert on the meadow bank without carving or uplifting a broad pond shelf.
Scatter exclusions keep trees and rocks out of both culvert mouths.

Trees are the real models all the way out to the theme's visibility distance,
about 400 m, and they fade into the fog. There is no second low-poly
stand-in. In `alpine.json`, vegetation follows four altitude zones: valley
broadleafs (`pp_broadleaf_1..2`), flowering shrubs, ferns, and wildflowers from
`-40` to `240 m`; an intermixed broadleaf + pine transition (`110–240 m`); pure
conifers (`pp_pine_1..5`) and alpine shrubs up to the `490 m` treeline; and
treeless granite cliffs, crags, scree, and snow (`snow_line_m = 580 m`) above
the treeline. They do not cast shadows: shadowing the near trees tripled the
frame time on the start straight. Past 120 m from the road, about two in
five trees are left out so the outer hillside stays a forest without
filling the view with trunks. Landmark footprints and the sight corridor
still clear trees.

Landmarks that pass a look at the rider's-eye frames are placed from original
CC0 `penguin-pass` models (`pp_*`). Every non-spanning landmark child prop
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
(`pp_world::Crowd` driving `CrowdGroup` nodes with `pp_fan_alpine`,
`pp_fan_jersey`, `pp_fan_hiker`, `pp_fan_winter`, and `pp_fan_casual`) line the
start/finish arch, segment finish arches, village lanes, and sprinkled roadside
cheer pockets along climbs and crests, waving, clapping, and tracking passing
riders while distance-culling ticks beyond 165 m. A vista sits ahead of a bend, on the outside, past the
apex. A roadside site is 13 to 26 m from the centreline. A crest site is what
the road climbs toward. Something that spans the road (`arch` in desert) stands
on the centreline, past the first 700 m, so the rider goes through it. Trees,
rocks, and tall grass stay out of each footprint plus an 8 m margin, and trees
are thinned along the sight line from the reveal point.

Alpine courses ring the route with a strictly exterior annular multi-peak
horizon amphitheatre (`r = bound_r + 520 m .. bound_r + 2,250 m`, roughly
1,250–1,800 m above local ground, zero vertices inside the course bounding
radius), and `pp_mount_penguin` sits on the north-west rim facing back toward
the valley start. Long or tall bridge crossings spawn `pp_viaduct` pitched to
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
