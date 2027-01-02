# World ground

For a short overview of how a world is built and what an author controls,
start with [world-pipeline.md](world-pipeline.md).

Biome palettes, sky and haze rules, and the transition off photoreal textures
are in [art-direction.md](art-direction.md).

Godot-free owners: [`pp-theme`](../crates/pp-theme) (theme JSON),
[`pp-ground`](../crates/pp-ground) (`Field`, relief, road index),
[`pp-scatter`](../crates/pp-scatter), [`pp-place`](../crates/pp-place)
(placement and kit parse), [`pp-world-mesh`](../crates/pp-world-mesh) (bake
and road planning), [`pp-world`](../crates/pp-world) (chunk planner), and
[`pp-atmosphere`](../crates/pp-atmosphere) (time of day and weather).
Landmark layouts live in [`godot/kits/`](../godot/kits/); Godot
[`world/landmarks/`](../crates/pp-godot/src/world/landmarks) loads kits and
runs `ops`. [`pp-view`](../crates/pp-view) (HUD, menus, camera numbers, and
sound mix) depends on [`pp-theme`](../crates/pp-theme) for theme JSON on
screens. Godot-free crates load a biome stem through
[`Theme::from_stem`](../crates/pp-theme/src/load.rs); at runtime Godot still reads
`res://themes/<name>.json` via [`theme.rs`](../crates/pp-godot/src/theme.rs).
Crate map: [AGENTS.md](../AGENTS.md).

The ride stands on one height function, `Field::height`. The shaping
contract for cuts, fills, tunnels, cliffs, holes, and protected
corridors is [earth-shaping.md](earth-shaping.md). `bake_surface` stores pre-feature
relief. `height_exact` applies pads, rivers, notches, gallery mounds, cliff
faces, and branch roads on the exact relief. `height` fades that relief to the coarse
bake, then applies the same operators. Within 96 m of the
centreline the relief base is the exact formula, so the road bed and its banks are
not a coarse grid. On a trail course, chunk quads near the centreline split to
1 m and drop just under the ribbon; the trail ribbon uses a gently crowned flat
tread whose outer skirt tucks into the sunk grass bed without a deep trench.
`Field::height` itself stays the bank-top bed. Road courses are unchanged. Past 192 m it is a baked sample of the same formula. The
fade between them depends only on position.

**Authored troughs.** A course with a `trough` object takes its ground from
[`TroughLand`](../crates/pp-ground/src/trough.rs) and
[`TroughGround`](../crates/pp-ground/src/trough_road.rs) in place of
procedural relief. [`pp-world-mesh/src/trough/`](../crates/pp-world-mesh/src/trough/)
bakes the whole landform, its water, far forest, roadside furniture, and props
once, and [`world/trough.rs`](../crates/pp-godot/src/world/trough.rs) draws
them with the `godot/shaders/trough_*` shaders. `ground_style: "fjord_turf"`
gives the asphalt Norwegian markings. See [trough.md](trough.md).

**Base map.** [`Field::base_map_height`](../crates/pp-ground/src/heightfield.rs) and
[`relief::base_map_height`](../crates/pp-ground/src/relief.rs) answer land height at `(x, z)`
from theme [`Relief`](../crates/pp-theme), field seed, and zone `cut_bias` only. Vertical
zero is [`relief::BASE_MAP_DATUM_M`](../crates/pp-ground/src/relief.rs) (`0.0` m), not
centreline sample Y. Optional theme `relief.valley_floor_m` and
`relief.foothill_rise_m` shape both the pre-road base map and live relief: a flat alluvial plain at
the floor elevation, then a gradual transition through rolling foothills into
full mountain relief as height rises above the floor by the rise distance.
Rivers, pads, notches, galleries, cliffs, branch roads, village terrace, and
the road bed live on [`Field::height`](../crates/pp-ground/src/heightfield.rs).
Ride height and grade come from the stored `[x, y, z]` centreline; see
[course-height.md](course-height.md). No shipped generator reads the base map.

Corridor chunks cover the road. Outside them there is one far mesh: a 64 m
grid out to about 1.2 km past the course, then a 256 m grid out to about 5.6
km. Cells that sit wholly inside a corridor chunk are left out. Where a finer
edge meets a coarser one, the in-between vertices lie on the coarse edge.
Every open edge has a skirt that drops 40 m, so a gap cannot show sky.

**Occlusion culling.** Computer Forward+ already depth-prepasses. Godot
occlusion still needs simplified `OccluderInstance3D` shapes; the runtime
world cannot use the editor Bake Occluders tool. `upload_terrain_chunk`
can attach a coarse `ArrayOccluder3D` for that 128 m chunk: a 32 m cell
grid whose height is the lowest nearby draw-mesh sample, skirts dropped.
The occluder is a child of the chunk group, so unload `queue_free` drops
it with the terrain. Scatter MultiMeshes stay occludees and are not
occluders. The road ribbon, rider meshes, start arch, hut, posts,
furniture, galleries, and guard rails set `ignore_occlusion_culling` so a
coarse hill cannot hide the ride. Closed loops also keep a whole-ride
`FarRoad` coarse ribbon per main-road slice; full-detail slices swap in over
it as the rider approaches. The HUD is 2D.

`godot/project.godot` leaves
`rendering/occlusion_culling/use_occlusion_culling` off. A Penguin Pass
chase bench (`shot.gd --bench --frames 240`, 1280×800) on this machine
was slower with occlusion on:

| Pass | min ms | avg ms | p95 ms | max ms |
| --- | --- | --- | --- | --- |
| Occlusion off | 8.40 | 11.36 | 17.17 | 38.57 |
| `PENGUIN_PASS_OCCLUSION=1` | 9.70 | 12.98 | 18.20 | 30.85 |
| Occlusion off, repeat | 8.44 | 11.11 | 17.32 | 23.09 |
| `PENGUIN_PASS_OCCLUSION=1`, repeat | 9.13 | 12.00 | 18.78 | 47.62 |

`PENGUIN_PASS_OCCLUSION=1` turns the ride viewport culling on and spawns
the chunk occluders for another bench. `PENGUIN_PASS_OCCLUSION=0` forces
them off. With the project setting off and the env unset, upload skips
the occluder nodes.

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
haze eases with live weather: clear sunny days push `ridge_haze_start` back to
`420 m` and lighten `ridge_haze_strength` to `0.18` (`0.14` on horizon peaks)
so ridges stay crisp, while cloudy, rainy, and foggy weather return to
`ridge_haze_start = 240 m`, `ridge_haze_end = 2000 m`, and
`ridge_haze_strength = 0.42` (`0.24` on horizon peaks), stepping midground
ridges back into the fog mist colour, lifting deep valleys below the rider with
subtle altitude-grounded mist, and melting the outer reach into the sky horizon. The paved road ribbon uses a
6-vertex cross-section that keeps the 4.8 m carriageway flat while sloping its
outer gravel shoulders smoothly down to bury below the `-0.22 m` terrain bed
and fading its verge (`depth_prepass_alpha`) right around ground contact, so
rider shadows cross the shoulder continuously with no floating step. At every
bridge and viaduct crossing, `plan_road_runs` terminates the approach and exit
ribbons with exact flush endpoints plus a `0.28 m` under-deck tuck (`-2.5 cm`)
so no daylight or water seam can open between the asphalt and deck. On
`CourseKind::Road` routes, `surfaces` spans paint
the same 7.2 m ribbon directly: `cobblestones-hard` / `cobblestones-soft` and
`brick-road` use a 4.8 m textured carriageway with dressed stone kerbs and a
calm, low-frequency painterly verge tinted from the active theme's `verge_color`
and base ground colour (world-space noise synced with the terrain shader's
roadside verge rather than tiled gravel); `gravel` and `off-road` fill the full
tread with the matching
CC0 stylized textures from `godot/assets/penguin-pass/textures/road_*.png`.
Smooth pavement and gaps without a span use `road_asphalt.gdshader`: clean
anti-tiled tarmac driven by a per-biome `1..=10` `road_wear` sun-baked scale
(`godot/themes/<name>.json`, optionally overridden per course via `road_wear` in
`route.json`; `1` = freshly laid dark blacktop with crisp paint, `5` =
sun-washed mountain pass, `8` = bleached dusty highway, `10` = heavily sun-baked
and cracked backroad). It pairs distance-faded normal relief (`asphalt_normal`),
broad sun-weathering, wheel-track sheen, anti-aliased off-white lane markings, a
biome-matched gravel/earth shoulder (`verge_color` and `verge_ground_color`
synced with terrain Layer E), native `wetness` puddles, and lane-centered
authored road-wear texture stamps (`road_asphalt_stamps.png` +
`road_asphalt_stamps_normal.png`: car skid tracks, alligator crack web, tarmac
repair patch, tar snakes) sized to one `2.35 m` traffic lane whose spacing
scales smoothly with `road_wear` (~1.6 km at `1`, ~1 km / 500 m–1.5 km at `5`,
~360 m at `10`). `road_stylized.gdshader` applies clean anti-tiling, subtle
weathering, wheel-track wear, biome-matched verges, and native `wetness` across
town cobble, brick, gravel, and dirt surfaces.
On smooth asphalt only, `smoothed_road_bank_rad` tilts the ribbon cross-section
from boxed `signed_curvature_at` samples (faded to level within 16 m of bridge
crossings and 12 m of overhead galleries). The bank is then slew-limited to
about 0.5° per metre so bend entries, exits, and S-bends ease instead of
stepping at each sample. Closed loops run at most four smoothing passes; if
the profile has not settled by then, it finishes as the average of a lower
and an upper envelope, so the build cost stays fixed. The banked ribbon inserts
rings about every 0.25 m
and shades from the local mesh frame, so the paved surface stays continuous
through those joints. Asphalt grain uses smooth noise rather than hard
half-metre cells. Tyre contact, bots, and the ribbon
share the same bank height (`road_bank_tyre_dy`). Speed-coupled corner lean uses
`road_corner_lean_rad` with a ~0.18 s curvature filter on the rider; the chase
camera rolls via `chase_corner_roll_rad` and clamps height to 3.85 m under gallery
roofs. Authored `galleries` tile CC0 `pp_avalanche_gallery_bay` modules (open-side
yaw for valley colonnades) or `pp_rock_tunnel_portal` / `pp_rock_tunnel_bay` chains;
scatter, guardrails, and kilometre posts skip the covered corridor. A rock tunnel
is a continuous tube: roof, walls, and floor. The tube interior is that authored
`pp_rock_tunnel_*` mesh. `Field::height` is a heightfield, one Y per XZ, so it
cannot hold a roof and a floor at the same XZ. For `RockTunnel` (`cliff_side == 0`),
Closed courses call `Field::set_cliffs` from optional authored `cliffs` in
route JSON after gallery mound fill (`cliff.rs`; crease meshes stay separate).
`Field::set_slopes` stays empty on shipped loops; `slope.rs` holds the shared
designed-face rise for cliffs and future authored `slopes`.
`Field::with_gallery_mounds` fills real alpine terrain continuously over the
tunnel roof (`road_y + 11.5..13.5 m`, tapering off across `14..46 m` laterally)
and keeps the open approach road in front of the stone portal clear. Terrain stays
continuous around the portal masonry and must meet the `±8.2 m` stone wing-walls.
Hole (`Field::in_tunnel_portal_hole` / `Field::in_terrain_hole`) is leftover for
the doorway the heightfield cannot close. The leftover hole is the doorway only.
The tunnel is the continuous tube around that masonry. `bake::build_chunk_mesh`
skips those doorway quads so stray dirt triangles do not cross the stone mouth.
`CourseKind::Trail` routes use dedicated CC0 singletrack textures
(`godot/assets/penguin-pass/textures/trail_gravel.png` and `trail_dirt.png`,
`tile_m` 2.0 m and 2.2 m) with single-line centre wear and noise-feathered verge
edges, distinct from the 7.2 m `road_gravel` and `road_dirt` road textures.

**Penguin Pass** (`penguin_pass`) omits `water_table_y`. Alpine theme relief
uses `valley_floor_m` for a shallow meadow alluvial plain around the resort;
`village-lane` terraces and the wooden creek bridge sit on that floor. The
world-length `village_creek` ribbon slopes gently onto and across the plain,
stays monotonically downhill through resolve, and crosses under the deck as a
shallow meadow channel—not a subdivided lake plane.

**Millbrook Crossing** (`millbrook_crossing`) ships a valley alpine lake on a flat
water table (`water_table_y: -2.40 m`) paired with three world-length
inlet/outlet `rivers` (`mill_outlet`, `north_inlet`, `west_outlet`) that
cross the styled bridges and continue until they leave rider sight, join the
lake, or reach the world edge, plus a grade-separated Figure-8 crossing where the upper
ridge road passes `14.5 m` above the `72 m` `RockTunnel` (`closed_course_field`
omits interior rock-tunnel samples from the roadbed heightfield so the upper road
owns the hillside above the barrel vault, while `build_chunk_mesh` subdivides
portal zones into `1.0 m` fine sub-quads so leftover doorway holes stay tight
to the stone mouth).

**Redrock Caldera** (`redrock_caldera`) reuses the same flat `water_table_y`
oasis layout on `godot/themes/desert.json`: world-length oasis rivers and a
canyon wash under three distinct crossings, Arroyo ride-through adobe
town blocks, palm-lined lagoon shores, and a grade-separated Figure-8 where the
upper mesa road passes **`20.5 m`** above the **`76 m` `RockTunnel`** at
**`85.0°`**.

Authored `rivers` on a course shape a grounded U-shaped channel into
[`pp_world::Field::height`] via [`Field::set_rivers`]. `Field` resolves each
river so `water_y` sits at least `0.40 m` under adjacent uncut ground, carves
the full `width_m` bed to `water_y − depth_m` as the lowest point in its
corridor, and cuts banks smoothly down from natural relief without raising
levees. By default (`valley_width_m: 0.0`), `Field::with_rivers` blends banks
over a narrow `5–14 m` cut beyond each waterline edge; when a sloped
mountain-valley river sets optional `valley_width_m > 0.0` (e.g. `40–80 m`),
`Field::with_rivers` expands both `river_bounds` and the bank blend width to
`max(default_bank_blend, valley_width_m)` so surrounding hillsides down-carve
smoothly into a broad concave V/U valley envelope (strictly `height.min(...)`,
with endpoint tapers and zero raised berms) while still protecting nearby road
shoulders. Water does not flow uphill: each river is walked from its high inlet
or source downstream, and resolved `water_y` stays monotonically
non-increasing along the ribbon. A `water_table_y` lake is one flat surface;
inlet rivers meet it at or above that elevation, outlet rivers leave at or
below it and keep falling. When a watercourse must cross a hill, the hill is
cut so the channel stays at or below the upstream water surface—a culvert or
tunnel through the hill is valid only when the outlet is no higher than the
inlet. Per-point bank clamping alone can still leave a ribbon that climbs a
hillside; after clamp, the downstream profile must not rise. Parallel road
shoulders stay protected near the centreline except
under bridge [`GroundNotch`] spans. The river itself is world-owned: the
authored polyline runs the natural watercourse through the landscape, not a
short stub that starts and ends beside the deck. From the chase camera the
channel should still read upstream and downstream after the bridge leaves
the frame. When a course declares `water_table_y`,
[`Field::set_water_table_y`] keeps valley rivers on that table and still
down-carves, including low levee strips inside the lake. `plan_rivers` emits
plain descriptors: a water-table bounds record, plus sloped ribbons for
rivers that sit above the table. Godot (`pp-godot/src/world/water.rs`) builds
the pure-water `ArrayMesh` (with a small `0.85 m` hidden tuck under the cut
earth and zero land attached) on the budgeted main-thread upload and shades it
with `river_water.gdshader` driven by `Theme.water.deep_color` and
`Theme.water.bank_color` (`diffuse_burley`, `specular_schlick_ggx`, roughness
`0.12–0.30`, animated procedural ripple `NORMAL_MAP`, distance-faded sun
glints, Mobile `DEPTH` shoreline bands, calm depth-gated `SCREEN_TEXTURE`
shallow refraction with damp-bank darkening, organic shoreline foam, subtle
downstream flow streaks, and sky fresnel). Each uploaded `River_<id>` node also
attaches a terrain-only Mobile `Decal` family (`BankDecals`, layer 2 cull mask
so roads, bridges, props, and riders stay untouched; one seamless collar decal
for a `WaterTable` or a capped `<= 6`-per-chunk chain along a sloped `Ribbon`,
staying within Mobile's 8-decals-per-surface budget) that softens the dry bank
edge immediately above `water_y` and streams/frees with the water surface. Scatter, landmarks, and audio query [`Field::river_edge_distance_m`],
[`Field::is_in_river`], and [`Field::water_table_y`]. Closed courses call
`set_rivers` and `set_water_table_y` from `closed_course_field` after bridge
notches. Terrestrial scatter (trees, bushes, grass, flowers, rocks, posts) and
non-aquatic landmark props skip both `is_in_river(..., 0.8 m)` and ground at or
below `water_table_y + 0.45 m` so foliage and buildings never stand underwater;
`QuayWall` furniture automatically prefers the lower lake-facing shore when no
river polyline is within `30 m`. Riverside `watermill` landmarks snap directly to
`Field::rivers()`, while `river_dock` snaps to an authored river within `40 m` or
marches outward to the exact `water_table_y` lake shoreline, seating `pp_dock_boat`
right on the water edge with flanking `pp_reeds` and a dry gravel landing spur.
On desert-themed courses, `river_dock` swaps the alpine `pp_willow_2` dock shade
tree for `pp_palm_oasis_2`. The jungle theme (`godot/themes/jungle.json`) sets
`ground_style` `jungle_canopy` and fills `Theme.water.dock_tree_pair_id` with
`pp_jungle_dock_2` beside `pp_jungle_dock_1`.

Town blocks (`shop_row`, `town_square`, and `town_church`) pave their street
frontages and civic courtyards with modular 3D glTF slabs (`pp_sidewalk_slab`
overlapped at `9.50 m` pitch flush against the outer road shoulder at
`road_dist ≈ 3.50 m`, and `12 m × 12 m` `pp_plaza_slab` tiles under shop
courtyards, the `3×2` town square, and the `2×2` churchyard), seating street
lamps, benches, stalls, and civic props directly atop the raised stonework while
keeping `manifest_paving_prop` clear of the `±3.5 m` carriageway and authored
rivers. Town side-streets, civic entries, and rural driveways continue to use real
[`road::build_ribbon`] connectors (`connecting_road` in
`world/landmarks/placer.rs` and kit `connect_road` ops)
instead of flat procedural aprons. Each connector starts flush at the main road
edge (`road_dist ≈ 2.2 m`, tucked cleanly under the paved carriageway), hugs
`Field::height(wx, wz) + 0.08 m`, and stops cleanly before any authored river:
`shop_row` blocks add perpendicular `4.0 m` cobblestone side-alleys at
`local_x = +23.5 m`, `town_square` and `town_church` add `4.0–4.2 m` cobble
entry roads (`road_cobble_material`), and rural/riverside sites (`watermill`,
`river_dock`, `farmhouse`/`farmstead`, `winery`/`mill`, and `village`) link to
the main road with `3.8–4.0 m` gravel lanes (`road_gravel_material`).

**Road-following `street` kit op.** For a curved or long town frontage, one kit
may hold a single `street` op in `ops` instead of rigid `sidewalk_strip` /
`plaza_pad` chords. Pin the kit with `side: "left"` or `"right"`,
`parallel_to_road: false`, and `skip_terrain_pad: true`; `road_m` only anchors
the site—paving and props are authored in road coordinates and follow centreline
bend exactly. The frame uses `along` (metres from the pin along site-local +X;
on the rider's right +along is forward, on the left backward, wrapping the
start/finish seam on closed loops), `out` (metres from the centreline on the
pinned side, always positive), and `turn_deg` (`0` = glTF +Z faces the road,
same sense as kit yaw; layout is unchanged when the course is ridden in reverse).
Carriageway is flat for |out| ≤ 2.4 m; riders use |out| ≤ 2.05 m; the ribbon
shoulder slopes from 2.4 to 3.6 m. Example:

```json
{
  "id": "old_town_example",
  "skip_terrain_pad": true,
  "ops": [{
    "op": "street",
    "paving": [{"from": -30, "to": 30, "inner": 2.4, "outer": 14, "surface": "road_cobble"}],
    "props": [{"name": "House0", "id": "pp_house_2", "along": -20, "out": 11, "turn_deg": 0}],
    "fans": [[-10, 5.0], [4, 5.5]]
  }]
}
```

`paving`, `props`, and `fans` are all optional. **Paving** (`from` < `to`):
`inner` defaults to 2.4 (clamped); `outer` at `from`; `outer_end` defaults to
`outer` (linear across the band); `taper` narrows each end to zero width;
`lift` raises the top above the road deck (`0` flush; ~`0.12` with `inner` ≥
3.0 for a raised footway); optional `lift_end` ramps lift smoothly from `from`
to `to` (shader `band_lift` is the max of the two ends); overlapping bands
should differ in `lift` by ≥ 0.015 m; `outer` or `outer_end` may equal `inner`
at one end for a one-sided taper to a point, but not both ends; `surface` is a
manifest texture id (`road_cobble`, `road_brick`, …);
`tint` is an RGB multiplier. The top never dips below terrain; skirt geometry
drops stone edges into the ground; flush inner at 2.4 m hides the grassy
shoulder. **Props**: `name`, `id`, `along`, `out`, optional `turn_deg`, `y`,
`scale`, and `footprint` `[half_x, half_z]` override. The origin sits on the
highest paving top under it, else terrain. Oriented footprint samples must stay
≥ 3.0 m from the road centreline; otherwise the planner pushes outward up to
3.0 m, then drops the prop. `./x course-check` reports a `road-model` error if
any street prop was pushed or dropped. **Fans**: `[along, out]`; spectators face
the road on paving tops, with out ≥ 3.6 m. Pair authored town zones with
`"furniture": "paved-street"` and keep `"enclosure": "village-lane"` for flat
ground—see [course.md](course.md). That furniture skips automatic lamps,
reflector posts, milestones, guard rails, and automatic roadside/start crowds,
and clears automatic scatter within 30 m of the centreline; cobble and brick
road ribbons drop their painted edge kerb only where a flush `street` gutter
band actually covers that roadside edge, so kerb paint stays outside unfinished
approaches. Road-spanning
gatehouses use a separate kit with `"spans_road": true`,
`snap_to_centerline: true`, pinned `side: "span"` (model spans local X; keep ≥
7.5 m clear width and ≥ 6.5 m clear height). Planning and the road frame live
in [`pp-place/src/street.rs`](../crates/pp-place/src/street.rs); paving grid
meshing in
[`pp-world-mesh/src/street_paving.rs`](../crates/pp-world-mesh/src/street_paving.rs);
`road-model` lint in
[`pp-world-mesh/src/street_lint.rs`](../crates/pp-world-mesh/src/street_lint.rs);
Godot upload, props, and street fans in
[`world/landmarks/compose/street.rs`](../crates/pp-godot/src/world/landmarks/compose/street.rs);
band shading in
[`godot/shaders/street_paving.gdshader`](../godot/shaders/street_paving.gdshader)
(UV along × out metres, manifest surface bind, kerb/gutter/grate cues, weather
with the road).

A course crossing cuts the ground under its span down to the deck drop. The
notch sits centred under the bridge along terrain-driven flow (42 m samples on
each side of the road pick the downhill direction, outside the crossing cut).
That notch is the bridge seat only. The crevasse or gorge it sits in is a
world cut with its own open and closed length; it must not begin and end at
the abutments while still in view of the road.
Its longitudinal `half_length_m` is inset cleanly inside the solid masonry
abutments / viaduct end piers (keeping the full barrel arches open while
preventing the 4 m terrain grid from sloping into a pit outside the bridge
approach), spanning 16.8 m across
the flow (8.4 m each side, clearing only the creek under the arch and each
culvert mouth), with compact 3.8 m side blends and no basin pads. The floor
sits 4 cm below the riverbed props so meadow grass does not poke through the
water kit. `CrossingStyle` selects the prop and notch inset: `StoneArch` (default)
tiles short valley stone-arch decks with native `pp_bridge` and `pp_bridge_half`
pieces at scale `1.0` (at least 0.6 m overlap; fewer pieces and less overlap win
on ties) instead of stretching one mesh; long/tall `StoneArch` and `Viaduct`
each place one length/height-scaled `pp_viaduct`; `CoveredWood` uses `pp_bridge_covered`
(3.0 m deck, abutment inset 1.85 m); `IronTruss` uses `pp_bridge_truss` (4.0 m
deck, inset 2.25 m). The chase camera applies the same 3.85 m roof headroom
clamp in galleries and through covered/truss bridges (±8 m along the span).
Where a crossing sits on an authored river (`is_in_river` at the span centre,
6 m margin), the continuous ribbon replaces the modular `pp_creek_tunnel` /
`pp_creek` chain and culvert scatter exclusions. Elsewhere the game still snaps
`pp_creek_tunnel` → `pp_creek` (under the arch) → `pp_creek_tunnel`. Scatter
exclusions keep trees and rocks out of both culvert mouths when those kits spawn.

Trees are the real models all the way out to the theme's visibility distance,
about 400 m, and they fade into the fog. Scatter MultiMeshes and landmark
kit meshes keep Godot mesh LODs from the imported catalog, so mid-distance
instances draw a lower triangle count while nearby trees and landmarks keep
the full silhouette. Runtime `GLTFDocument` fallback generates those LODs
on load. Visibility ranges still hide far scatter. Procedural terrain,
road, water, and rider meshes stay full detail. In `alpine.json`, vegetation follows
altitude zones: valley broadleafs (`pp_broadleaf_1..5`), flowering shrubs,
ferns, and wildflowers from `-40` to `290 m`; an intermixed broadleaf + pine
transition (`110–290 m`); pure conifers (`pp_pine_1..8`) and alpine shrubs up
to the treeline (`560 m` / `710 m` subalpine krummholz); and treeless granite
cliffs, crags, scree, and snow (`snow_line_m = 580 m`) above the treeline.
`jungle.json` keeps the same absolute-altitude banding. Valley-covering
scatter (trees, ferns, grass, basalt rocks, distant canopy clumps) and the
`jungle_floor` / rock ground layers run from `-220 m` so Welcome to the
Jungle still plants roadside cover on the below-crest valley floor.
`mossy_slope` stays `[140, 720]` and cliff moss stays `[80, 620]`.
`./x course-check` fails `scatter-altitude` when a ride elevation sits
outside every roadside scatter band.
Individual hero trees taper organically out to `160–175 m`, while ultra-light
multi-tree **distant forest clumps** (`pp_forest_clump_broadleaf_a` out to
`560 m`, `pp_forest_clump_pine_a`/`b` out to `620 m`, visibility `1,200–1,400 m`
with a `180 m` fade margin) overlap from `125 m` onward across the broader
distant scatter scan (`visit_chunks` up to `640 m`) so wooded hillsides stay
densely vegetated without a hard tree cutoff line. Midground granite cliff ribs
(`pp_cliff_granite_a`/`b`) extend to `260 m` (`900 m` visibility with a `160 m`
fade margin) to punctuate steep alpine slopes, and `farmland.json` scatters
sparse distant broadleaf woodlots (`pp_forest_clump_broadleaf_a`) out to
`520 m`. Every scatter kind, small props, signs, guard rails, crowds, and
herds cast shadows within a `72 m` horizontal radius of the rider.
Buildings, structures, and props `4 m` or taller cast out to the theme
`shadow_distance`. The road ribbon, paving, water, and distant stand-ins
do not cast and still receive shadows. Scatter layers get a near
`MultiMesh` only while in range; membership refreshes when the rider
moves about `12 m`. A distant forest clump instance casts when it sits
inside that radius. The rider still casts a shadow. The sun uses two
parallel splits, a `4096` map, and the theme `shadow_distance`
(`280–360 m`). The radius stays close to the rider so the shadow pass
stays bounded. The owner verified this look in game. The full shadow rule
for every kind of object is in
[performance-decisions.md](performance-decisions.md#shadows). For `tree` layers whose road-distance span
exceeds `30 m`, `pp_scatter::plan_chunk` applies a deterministic
noise-warped organic outer taper over the outer 35% of the span (shifting the
effective edge by `±18%` with ~90 m world-space grove noise) so forest tongues
and meadow clearings replace hard parallel tree cutoffs while `min_road_m`
stays strictly enforced. Past 120 m from the road, about two in five near-road
individual trees are left out so the outer hillside stays a forest without
filling the view with trunks; distant clump layers (`min_road_m >= 80 m`) keep
their calibrated density cleanly across the transition. Landmark footprints and
the sight corridor still clear trees.

Automatic outside-of-bend vista clearing (`pp_scatter::VistaWindow` and
`keeps_vista_open`) clears ~85% of `tree` instances on the outside hemisphere
(`95 m` radius) of elevated mountain bends (`elev >= 140 m`, heading change
`>= 32°` over `100 m`) while preserving low grass, wildflowers, bushes, rocks,
and inside-of-bend forest. `Field` also derives automatic bend-driven sidehill
enclosure from smoothed centerline curvature (~160 m Hann window, capped at
`±0.65` bias) so roads naturally wrap around inside mountain spurs with open
outside valley views, paired with gentle low-frequency valley-bowl framing in
`pp_ground::compose_directed` (`45–260 m`) so undirected roads do not
drop off on both shoulders like a raised causeway. Authored `CourseZone` spans
(`course.zones()`) drive both terrain and scatter: `Field::set_course_zones(course)`
gives explicit `cut_side` (`left`, `right`, `both`) overrides full priority
over automatic curvature bias with smooth ~50 m transitions,
while `keeps_zone_scatter` honours `scatter_density` (deterministic thinning
when `< 1.0`) and `enclosure` (`open-left` / `open-right` clear trees on the
open drop side, `village-lane` pushes tall trees outside `16 m`, and
`forest-tunnel` preserves full near-road forest density without vista thinning).
`enclosure: village-lane` also engineers a level town terrace in
`Field::height_exact`: along-track strength fades over ~30 m at zone edges, the
building shelf from `4 m` to `24 m` off the centreline blends gently to local
road elevation, and relief returns between `24 m` and `38 m`; river carving still
runs afterward so creeks beside a town keep their full channel. Landmark pads
Hermite-fade from zero within `4.2 m` of the centreline to full strength beyond
`6.2 m` so snug ride-through plazas level without touching the paved ribbon.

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
deterministically varies candidate choice and rolls `rarity`. Shipped alpine,
farmland, and desert themes list the countryside kit ids eligible for auto
placement from `godot/kits/` (barns, hay barns, farmsteads, huts, wells, camp,
and the existing pasture/meadow/herd rows; desert also enables `temple` and
`ruin`). Ride-through town kits (`shop_row`, `town_square`, `town_church`, and
the desert `adobe_*` / `mission_church` ids) stay off these auto tables; a
closed generated loop with no authored `landmarks` array instead receives one
synthetic street cluster in `pp-place` placement. The placer finds near-straight
centreline runs (merging lap-end and lap-start pieces across the start/finish
seam on closed loops when both sides are straight), keeps any span whose longest
continuous piece can host the cluster, and prefers an interior straight that does
not touch the seam when its piece is about 200 m or longer or the whole span is
about 280 m. It picks one straight deterministically from `seed` and
`course.meta().theme`, tries each contiguous piece of a seam-wrapped span
longest-first, lays the cluster on a single piece so pins never wrap distance
zero, fits a compact Millbrook-style recipe (one or two bilateral row pairs
every ~70 m, then square and church—the one-pair layout needs about 180 m on that
piece; two pairs need more), and runs the normal countryside auto pass afterward.
Authored pins on built-in or player routes skip that synthesis entirely. When a
course
pins `"village"` or `"hut"`, the legacy Penguin Pass fallback hooks step aside
so the authored site is never duplicated. When a site spawns,
`LandmarkPlacer` records each prop and flushes batches: four or more copies
of the same mesh in one site become one `MultiMesh` per 64 m cell, and props
with children stay separate nodes. Every non-spanning landmark child prop
enforces a hard world-space road-corridor clearance rule in
`world/landmarks/placer.rs`:
`road_segment_distance(wx, wz) >= clearance_m + footprint_radius_m * scale`
(`ROAD_CORRIDOR_CLEARANCE_M = 7.5 m` for rural sites,
`URBAN_CORRIDOR_CLEARANCE_M = 3.8 m` for snug ride-through town kits such as
`town_square`, `shop_row`, `town_church`, and `watermill`) and snaps its Y
elevation to `field.height(wx, wz)`. Modular town and riverfront landmark ids
(`river_dock`, `willow_grove`, `redwood_grove`, spanning `bunting`) compose from
the same manifest props with no course-specific hardcoding. Desert Arroyo and
badlands composers (`adobe_row`, `adobe_square`, `mission_church`, `sandstone_arch`,
`desert_watertower`, `desert_windmill`, `lookout_tower`, and shoreline `oasis_palms`)
place the Redrock Caldera kit from the same manifest with buried skirts and
`URBAN_CORRIDOR_CLEARANCE_M` ride-through clearance. Authored
`CourseZone.furniture` (`stone-wall`, `wood-fence`, `parapet`, `pass-bollards`,
`timber-rail`, `snow-fence`, `snow-poles`, `quay-wall`, `town-lamps`, `paved-street`;
`guardrail` stays on the steep-bend builder) is planned in
`bake::plan_zone_furniture` and drawn as grouped `MultiMeshInstance3D` props under
`ZoneFurniture`, respecting zone enclosure, crossings, galleries, river water,
and landmark frontage clearance. `paved-street` opts out: landmark kits own lamps,
props, and spectators while the bake skips automatic zone furniture, reflector posts,
guardrails, crowds, and scatter within 30 m of the centreline. `plan_zone_furniture` skips a verge piece when
it sits on the same side of the road as a non-spanning landmark, lies between
the asphalt and that site’s pin (closer to the road than the landmark), and its
along-track distance is within the site’s `footprint_m`, with a small 5 m pin
radius still clearing pieces that land on the pad itself; spanning ids (`arch`,
`bunting`, `sandstone_arch`) do not open a gap. Pastures, meadows, barns, and hay yards use wooden
fences (`pp_fence` + `pp_fence_post`), while village lanes and stone courtyards
use `pp_stone_wall`. Each `pp_fence` and `pp_fence_gate` tile in a kit
`fence_run` or `fence_pen` rests both ends on the drawn terrain mesh
(`pp_world_mesh::terrain::drawn_terrain_ramp`), and `pp_fence_post` ends sit on that same surface. The
tile is sheared vertically, so rails ramp continuously up a hill and meet at
every joint while posts stay plumb. Each `pp_fence` tile has one joint post
centred on its local `-X` end and a matching middle post, so chained tiles
share a single post per joint and posts stand every 2 m. Fence variants keep
`allow_flip_180` off, and kit runs and `plan_zone_furniture` add a
`pp_fence_post` wherever a tile's bare `+X` end has no neighbour. When part of a `fence_pen` would fall
inside the road corridor, `LandmarkKit::fit_pen_off_road` turns the site to
face the road and shifts it outward just far enough for the whole pen to
spawn closed. Kit `stone_wall_run`, `fence_run`, `tiled_run`, and
`village_wall_run` ops still list every tile in JSON, but spawn and occupancy
skip a tile when it sits in a door corridor in front of a kit building (Godot
spawn reads manifest `building` / `hut` kinds from `Catalog`; occupancy and tests
use shipped manifests under the repo with the same id fallbacks, and the corridor
half-width is at least that prop's manifest `footprint_radius_m`, including tile
module overlap for roadside fences) or overlaps a
`connect_road`, `connecting_road`, or `road_edge_road` driveway ribbon, so garden
walls stay intact while doors and driveways reach the lane. Alpine meadows/herds (`animals`, `meadow`, `herd`) and
farmland pastures, barns, farmsteads, and hay yards spawn live animated herds
(`pp_world::Herd` driving `PastureHerd` nodes with `pp_cow_holstein`,
`pp_cow_brown`, `pp_sheep`, and `pp_pig`) that graze, wander within obstacle-free
walkable pasture bounds, keep near their own kind, follow the terrain slope,
and look toward passing riders while distance-culling ticks beyond 115 m (see
[animals.md](animals.md)). Roadside cheering fan crowds
(`pp_world::Crowd` driving `CrowdGroup` nodes, one skinned `pp_fan_*` person per
`FanVariant`) line the start/finish arch, segment finish arches, village lanes,
and sprinkled roadside cheer pockets along climbs and crests. Each person plays
their own `Idle`, `Wave`, and `Cheer` loops: idle while the road is empty,
waving as a rider approaches, cheering up close, with head and torso turned
toward the rider. Animation ticks run every frame within 65 m of the group,
at 20 Hz out to 165 m, and stop beyond. Course crowds are planned in the
bake (`plan_course_crowds` in `pp-world-mesh/src/scenery/crowds.rs`); each
group streams on its own course distance through
[`StreamSelector`](../crates/pp-world/src/stream_select.rs) with landmarks and
other roadside scenery. In-repo crowd and fan figure
look work goes to `grok-5-beta-high` ([art-direction.md](art-direction.md),
[people-style.md](people-style.md)).
Each fan stands on the drawn terrain chunk triangle from
`pp_world_mesh::terrain::drawn_terrain_y` (the same split and near-road
subdivisions as `build_chunk_mesh`, including trail tread sink), with soles sunk
about `3 cm` below that surface, unless the spot lies on a spawned paving slab
from landmark `sidewalk_strip`, `plaza_pad`, or `paving_prop` ops, or on a
road-following band from a `street` op (including kit-authored `fans`)—in that
case soles rest on the slab or paved walk surface,
whether the crowd or the landmark streamed in first. Fans stay upright and are
not tilted to match slope. A vista sits ahead of a bend, on the outside, past the
apex. A roadside site is 13 to 26 m from the centreline. A crest site is what
the road climbs toward. Something that spans the road (`arch` in desert) stands
on the centreline, past the first 700 m, so the rider goes through it. Trees,
rocks, and tall grass stay out of each footprint plus an 8 m margin, and trees
are thinned along the sight line from the reveal point.

The start/finish arch prop id is optional `start_arch_id` in theme JSON
(defaulting to `"pp_start_arch"` when omitted or empty, and falling back to
`"pp_start_arch"` if the custom id is missing from the asset catalog).

The skyline recipe is `Theme.horizon`: `kind`, `hero_id`, `hero_scale`,
`massif_ids`, `inner_ring`, `outer_ring`, and `has_volcano`. `kind` `none`
draws no horizon. A non-empty `hero_id` plans that hero peak; on `kind` `ridge`
themes (`vineyard`, `gorge`, and the unknown-theme default), setting `hero_id`
(such as `pp_ridge_hero_peak`) replaces the legacy procedural cone completely
with the sculpted hero massif and `massif_ids` ring. `has_volcano` adds the
volcano plume (and a fallback cone only when `hero_id` is empty). Mesh planning
cycles `massif_ids` as owned strings from the loaded theme.

Alpine courses (`kind` `amphitheatre`) ring the route with a strictly exterior
annular base horizon range (`128 × 24` ridged multi-frequency arêtes with
slope-aware slate granite and high-elevation snow vertex colours across
`r = bound_r + 520 m .. bound_r + 2,250 m`, zero vertices inside the course
bounding radius), crowned by **two overlapping depth rings of sculpted Blender
hero alpine massifs** (`pp_massif_horn`, `pp_massif_ridge`, `pp_massif_wall`,
and `pp_massif_cirque`): an inner foothill/wall ring (`r ≈ bound_r + 680 ..
1,150 m`, heights `~600–950 m`) and a towering outer alpine spire ring
(`r ≈ bound_r + 1,450 .. 2,350 m`, heights `~1,000–1,650 m`) that naturally
step back into cool slate atmospheric fog. `pp_mount_penguin` sits on the rim
facing back toward the valley start (aligned with `course.horizon_bearing_rad()`
when authored, or the start sightline otherwise; mesa horizons fall back to the
theme JSON `horizon.bearing_rad` when the course omits a bearing), with a clear
`±0.24 rad` angular
corridor kept open on both massif rings while flanking horns and ridges frame
its silhouette. Long or tall bridge crossings spawn `pp_viaduct` pitched to
match the crossing's start-to-end road grade with a deep gorge notch and open
`pp_creek` chain below; short valley spans keep `pp_bridge` with stone culverts.
The desert horizon (`kind` `mesa_volcano`) keeps the sandstone mesa and adds a
dark cone with a crater, a leaning smoke column, and a warm rim. Neither has
to be in view from the summit.

Time of day and weather live in `pp_atmosphere`. `hour_at(time, ride_seconds)`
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
and the Moon is up. Fog scales the theme haze with the hour: a dry noon can
stay a light mist, while night and misty themes can reach thick valley soup,
and valley mist layers rise with that thickness.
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
shoulders, a headlight, and rain, snow, or desert dust as `GPUParticles3D`
under `Atmosphere`. Road, trail, and street paving materials register with
`register_weather_material` and take the current wetness and snow at once
(trails take snow only). The CPU sets emitting, amount ratio, colour, and
visibility from the eased weather state, emitting from ceiling/upwind slabs so
particles fill the rider-ahead volume evenly without underground or off-center
loss. Rain, snow, and dust hide while the rider is in an avalanche gallery, a
rock tunnel, or on a covered-wood bridge span, and resume on the open road;
open truss, stone-arch, and viaduct crossings stay uncovered. `precip.gdshader`
billboards each particle with uniform aspect ratio,
gentle snow/dust sway, distance fade, and `INSTANCE_CUSTOM.y` life fade.
`Atmosphere::default_atmosphere()` is clear alpine
noon, and the world build applies clear noon for whichever theme is loaded.

[`TimeOfDay::Auto`]: ../crates/pp-atmosphere/src/lib.rs
[`Weather::Auto`]: ../crates/pp-atmosphere/src/lib.rs
[`cloud_coverage`]: ../crates/pp-atmosphere/src/lib.rs
[`cloud_density`]: ../crates/pp-atmosphere/src/lib.rs
[`cloud_wind_mps`]: ../crates/pp-atmosphere/src/lib.rs
[`valley_cloud_opacity`]: ../crates/pp-atmosphere/src/lib.rs
[`cloud_seed`]: ../crates/pp-godot/src/world/atmosphere.rs
