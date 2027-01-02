# Art direction

The visual north star is **Handcrafted Stylized Scenic World**: bold, readable
silhouettes paired with rich secondary form, tactile authored materials,
directional lighting that turns shape, and layered atmospheric depth. It aims
well above flat low-poly or generic "vibe-coded" emptiness, while stopping
cleanly short of photorealistic uncanny valley.

The look draws from stylized worlds with strong craft identity—*The Legend of
Zelda: Breath of the Wild* / *Tears of the Kingdom*, *Lonely Mountains:
Downhill*, *Firewatch*, and *Art of Rally*. *Firewatch*'s atmospheric colour
layering remains an influence, not a mandate to flatten every surface into
unlit matte poster ink.

Indoor rides last 30–90 minutes on a Steam Deck (1280×800) or a 1080p TV,
running Godot 4.8 Forward+ at 20–75 km/h on computer builds. TAA is off unless the rider turns it on.
Android and iOS plans keep the Mobile renderer. Calm motion readability,
long-session eye comfort, and clear rider/road hierarchy remain non-negotiable.

[ui.md](ui.md) owns the 2D interface system. [blender-assets.md](blender-assets.md)
owns the Blender-to-Godot mesh pipeline. This document owns how the 3D world
looks.

## Who authors the look

This assignment applies to **in-repo agents** only. Outside contributors may
still use any assistant; maintainers review previews and verify shots the same
way.

**Grok 5 (`grok-5-beta-high`)** designs, authors, revises, and visually judges:

- UI look, images, buildings, landmarks, terrain, foliage, rocks, water,
  shaders, course-layout sightlines, animals/herds (`pp_animals.py`), fish,
  arches, `tools/models/*.py`, meshes, and textures
- Rider look: `pp-rider`, `pp_rider_*`, `pp_bike_*`, `tools/models/pp_riders.py`,
  rider preview look, character riders (penguin, goblin, orc, yeti, cyber)
- Humans: human figures and human anatomy/silhouettes
- Crowds: roadside fans `pp_fan_*`, `tools/models/pp_people_base.py`,
  `tools/models/pp_fans_base.py`, crowd figure look

Composer and every other slug that is not the assigned model hand visual slices
off. They do not author these themselves. An agent already on Grok 5 does
visual passes itself and hands only separate pieces to a `grok-5-beta-high` worker. If the
assigned visual model is unavailable, Grok 4.7 may be used in its place. Grok 5
may capture `./x shots` and run lint, tests, and typecheck itself.

See [`.cursor/rules/visual-work-models.mdc`](../.cursor/rules/visual-work-models.mdc).
Work goes in short passes: draft, show the user, discuss, then finish
([`.cursor/rules/do-the-work.mdc`](../.cursor/rules/do-the-work.mdc)).

## Visual targets

These files are **2D mood, palette, and atmospheric composition targets, not
screenshots of the current game** (same convention as [ui.md](ui.md)). Use them
for biome colour harmony, lighting temperature, and horizon layering—not as a
ceiling on geometric craft or material richness.

![Alpine morning day](img/art/concept-alpine-day.jpg)

Fresh alpine meadow and sculpted granite, cool gradient sky, stepped ridge haze,
cool slate shadows, calm charcoal road, rider as the brightest accent.

![Alpine golden hour](img/art/concept-alpine-golden.jpg)

Warm horizon wash into cool zenith, golden sunlit slopes against deep pine
silhouette, layered aerial perspective, road still low-contrast charcoal.

![Desert day](img/art/concept-desert-day.jpg)

Pale sky and desert haze, stratified mesa shelves, sunlit sandstone vs canyon
shadow, muted sage mid-values, clear road and rider contrast against warm
ground.

![Desert sunset](img/art/concept-desert-sunset.jpg)

Twilight sky bands (indigo → violet → coral horizon), rim-lit cliffs, deep
plum-indigo shadows, rider legibility on the dark road.

![Jungle day](img/art/concept-jungle-day.jpg)

Teal-to-seafoam sky, stepped jade-mist karst spires and twin-fang peak,
buttress-rooted kapok canopy, weathered ruin stone, laterite verges with
restrained terracotta blooms, jade river, rider clear on the quiet dark road.

![Jungle golden hour](img/art/concept-jungle-golden.jpg)

Cerulean zenith into mango-amber horizon mist, backlit karst silhouettes,
sun-grazed olive crowns and palm-thatch stilt houses over turquoise shallows,
cool slate-indigo road shadows keeping the cyclist legible.

## Principles

1. **Handcrafted stylization — richer than low-poly, short of uncanny.**
   Surfaces should feel *made*, not untextured and not photo-scanned. Give each
   material honest tactile identity (cleaved granite, furrowed bark, lime
   plaster, weathered oak, forged iron, damp moss, moving water) through
   authored colour breakup, normal relief, and differentiated roughness—without
   chasing hyper-real pore/grit detail that clashes with stylized riders or
   turns muddy in motion.
2. **Lighting that shows form.** Directional sunlight, cool sky or twilight
   shadow fill, grazing rim light, and restrained roughness-driven highlights
   let geometry turn naturally in 3D space. Water should read as wet, metal
   should catch a controlled glint, and architecture should hold crisp shade
   under deep eaves rather than flattening into uniform chalk.
3. **Rider and road read first.** The road stays a calm charcoal or natural
   surface stage; the cyclist holds the highest local contrast and accent
   saturation so they stay effortless to track for an hour straight and clear
   of the bottom HUD console.
4. **One cohesive world family.** Terrain, water, rocks, foliage, architecture,
   rider, and arcade props share one intentional `pp_*` silhouette and material
   grammar—never uncurated mixed third-party asset packs.
5. **Built for 800p and motion.** Invest detail in bold silhouettes, readable
   secondary form, and low-to-mid-frequency surface texture that stays clean at
   20–75 km/h on Steam Deck—never hair-thin cards or noisy micro-grit that
   shimmer and alias.
6. **Atmospheric depth in clean layers.** Distant ridges, valleys, and horizons
   step smoothly back into tinted mist; shadows always carry cool sky or
   twilight colour, never dead black.

### Not slop, not uncanny

Guard against both failure modes: flat, under-crafted emptiness on one side,
and noisy or uncanny photorealism on the other.

| Failure mode | What it looks like | Do instead |
| --- | --- | --- |
| **Vibe-coded flat slop** | Bare boxes, cones, `subdivisions=1` blobs; flat unvaried colour blocks; blanket `roughness = 1.0` chalk on water, iron, glass, and damp rock | Sculpt secondary form (chamfers, joinery, branching, overhangs, strata); author tactile surface breakup and per-material roughness/normal response |
| **Uncanny photoreal** | Hyper-real human anatomy/skin shaders beside stylized bikes; noisy megascan ground clutter; raw photographic HDR sky panoramas fighting the stylized sun | Keep characters, foliage, and terrain in one handcrafted stylized family; use authored stylized grain, painterly/procedural breakup, and the procedural sky + volumetric clouds |
| **800p motion shimmer** | Hair-thin alpha foliage cards, single-pixel spokes, high-frequency photo-scan gravel/grass that boils at ride speed | Opaque sculpted foliage clusters with generous feature thickness; broad normal relief and distance-faded detail that stays calm at 20–75 km/h |
| **Crushed contrast or eye fatigue** | Near-black wood/stone (`< 0.18` sRGB), blown-out whites, pure neon-on-black wireframe voids | Keep albedo luminance in `0.18..0.88` (up to `0.90` for snow/plaster), `COLOR_0 >= 0.55` sRGB, cool-tinted shadows, and harmonious biome palettes |
| **Mixed asset packs** | Uncurated third-party packs with clashing scale, saturation, and silhouette grammar | Author and refine unified CC0 `pp_*` meshes and shared material libraries |
| **Floating props on slopes** | Trees, rocks, or buildings cut flat at `Z = 0` hovering over 30–35° switchbacks | Buried roots, bedrock skirts, masonry foundations, and descending doorway sub-stairs below `Z = 0` (`origin_at_base: false`, `lift_m: 0.0`) |

## Visual hierarchy (value, saturation, and light response)

Front to back. Higher layers may carry stronger local contrast, accent
saturation, and crisp specular accents; background layers stay progressively
calmer and softer.

| Layer | Role |
| --- | --- |
| 1. HUD and menus | [ui.md](ui.md): `ink` `#0B1220`, `snow` `#F4F8FF`, `sun` `#FFD166`, seven-step effort ramp |
| 2. Rider and bike | `pp-rider`: highest local contrast; dark navy, white, orange kit; glacier-blue frame; satin frame and component highlights |
| 3. Road and verge | Calm charcoal asphalt `#343A42`–`#404752` or stylized cobble/brick/gravel/dirt, crisp off-white markings `#E8ECF2`, soft blended verge, restrained wear and wet-weather sheen |
| 4. Foreground props, landmarks, and water | Mid-value, medium saturation, rich secondary geometry and differentiated materials (stone, weathered wood, plaster, iron, glass, living water) |
| 5. Midground terrain | Lower contrast and frequency than foreground props; ecological colour breakup, broad slope/strata relief, subtle roughness contrast (turf vs damp rock vs snow) |
| 6. Horizon peaks, haze, and sky | Lowest local contrast; stepped atmospheric depth bands melting into the sky gradient and volumetric clouds |

## Biome palettes

sRGB hex targets for `godot/themes/*.json`, `crates/pp-atmosphere/src/lib.rs`,
and Blender prop textures. Tune in engine and `./x shots`; tables are the design
intent.

### Alpine (`alpine.json`) — morning day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#337ABD` | Bright clear alpine upper sky |
| Sky horizon | `#ADD4ED` | Open sunlit lower sky |
| Distant ridge haze | `#8FB8DB` | Crisp far-mountain aerial depth |
| Mountain rock | `#7D8894` | Exposed alpine rock faces |
| Summit snow | `#ECF1F6` | Peaks, snow fields |
| Meadow sunlit | `#6D8C46` | Sun-facing grass |
| Meadow mid | `#4E6E36` | Default meadow slope |
| Deep pine foliage | `#2E5739` | Forest mass, shadow side |
| Warm pine highlight | `#4A7A42` | Sunlit needle clumps |
| Granite rock | `#7E868C` | Boulders, talus |
| Basalt | `#494E57` | Dark volcanic rock |
| Refuge timber and shingles | `#A86A3D` | Hut wood, roof |
| Alpine water | `#2EA8B8` | Creek, tarn |
| Cool shadow tint | `#426185` | Shaded slopes, undersides |

### Alpine — golden hour shift

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#486684` | Cool upper sky |
| Sky horizon | `#F0D095` | Warm low sky |
| Distant ridge haze | `#C69DA4` | Pink-grey far ridges |
| Midground ridge | `#3F5D6B` | Layered middle distance |
| Sunlit golden meadow | `#C9953B` | Warm grass, sun faces |
| Deep pine silhouette | `#1F4A3D` | Backlit forest mass |
| Cool slate shadow | `#2E3D59` | Shaded ground and rock |

### Desert (`desert.json`) — day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#478FD6` | Crisp clear desert azure |
| Sky horizon | `#E3DED1` | Clean warm-pale sunlit horizon |
| Desert haze | `#D6C9BD` | Light distant desert air |
| Sunlit sandstone | `#D4965C` | Cliffs, mesa faces |
| Terraced mesa clay | `#B86D42` | Layered mesa strata |
| Deep canyon shadow | `#784A3C` | Slot shadows, north faces |
| Valley floor sand | `#C99B6E` | Flat ground |
| Pale sagebrush | `#AEB696` | Scatter, low scrub |
| Dark volcano cone | `#5B6270` | Horizon cone, crater rim |

### Desert — sunset shift

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#2E3566` | Deep twilight top |
| Sky mid | `#7B4678` | Violet mid-band |
| Sky horizon | `#F59B56` | Warm coral low sky |
| Distant haze | `#C96D7B` | Pink atmospheric veil |
| Sunlit rim cliff | `#C46144` | Rim light on mesas |
| Mid canyon | `#6B3447` | Middle value walls |
| Deep plum-indigo shadow | `#2A2347` | Canyon floor, lee sides |

### Farmland (`farmland.json`) — day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#3885D1` | Bright clear farmland sky |
| Sky horizon | `#DBE6DB` | Open sunlit horizon |
| Golden haze | `#C2D6E0` | Light clear-sky distance |
| Ripe wheat | `#D6A648` | Crop strips |
| Warm stubble | `#C4A566` | Cut field, paths |
| Olive pasture | `#5D7A42` | Grazing green |
| Hedgerow green | `#3B6136` | Lines, windbreaks |
| Barn red | `#9E3E34` | Farm buildings |
| Weathered timber | `#8C6A4A` | Fences, sheds |

### Jungle (`jungle.json`) — day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#298AB8` | Bright tropical sky gradient |
| Sky horizon | `#BDE8E0` | Luminous seafoam-sky horizon |
| Distant karst haze | `#8AC2C2` | Crisp far-distance jade-teal aerial depth |
| Distant karst ridge | `#447574` | Layered misty blue-jade horizon massifs |
| Sunlit canopy crown | `#6BA346` | Warm sunlit upper kapok, fig, and frond caps |
| Mid rainforest canopy | `#3B7A47` | Dominant emerald-jade foliage mass |
| Deep understory shade | `#24543D` | Cool teal-emerald undersides and dense hollows |
| Forest floor loam | `#2F5934` | Mossy shaded ground layer |
| Laterite earth & verge | `#8A6044` | Warm tropical red-brown clay road shoulders and cutbanks |
| Mossy karst / basalt rock | `#546158` | Cliffs, crags, mossy valley outcrops |
| Warm carved ruin stone | `#8C856F` | Weathered limestone ashlar on temples, arches, and monoliths |
| Bamboo & tropical timber | `#9E7648` | Stilt pilings, palapa posts, lookout framing |
| Palm thatch roof | `#B8985C` | Flared golden-straw village and tower roofs |
| Tropical blossom accent | `#D96B43` | Restrained hibiscus / heliconia blooms on roadside shrubs |
| Jungle river jade | `#2A827E` | Deep river channel and lagoon water |
| Jungle shallow bank | `#4DA696` | Luminous turquoise-jade river shallows |
| Cool shadow tint | `#386670` | Luminous blue-teal ambient shadow fill |

### Jungle — golden hour shift

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#385E7A` | Deep tropical dusk cerulean |
| Sky horizon | `#F0C684` | Warm mango-amber humid horizon glow |
| Distant karst haze | `#B89C8C` | Warm peach-violet mist veil |
| Midground karst silhouette | `#375B61` | Backlit blue-teal ridges |
| Sunlit rim canopy | `#B5983E` | Golden-olive sun-grazed leaf crowns |
| Backlit jungle mass | `#1E4D42` | Deep jade-teal forest silhouette |
| Cool humid shadow | `#233A4D` | Slate-indigo shaded floor and cliffs |

### Vineyard (`vineyard.json`) — day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#3E74A8` | Clear wine-country upper sky |
| Sky horizon | `#E4D7BE` | Warm sunlit hill horizon |
| Distant hill haze | `#DACEB5` | Soft Mediterranean valley mist |
| Vine leaf | `#4F6B38` | Trellised vine rows, pergola foliage, and quilted hillside rows |
| Hillside sage | `#697E46` | Sunlit cover plots and distant vineyard carpet |
| Vine soil & verge | `#8A6A45` | Tilled terrace earth and road shoulders |
| Chalky loam | `#A48862` | Sun-warmed hillside parcels and headlands |
| Cypress | `#2C4A34` | Tall dark vertical Italian cypress columns |
| Warm plaster | `#E2D0B0` | Village houses, church nave, chapel, and hillside wineries |
| Terracotta roof | `#B0573E` | Low-pitched hip/gable roofs and campanile cap |
| Terrace stone | `#8C8474` | Buried plinths, corner quoins, fountain trough, and cut-slope rock |
| Mill-race water | `#317688` | Deep channel water with `#488E96` shallow banks |

### Hidden unlockable course: Outrun / Synthwave (planned)

Design intent: same silhouette and geometry grammar (sculpted mountains, clean
road, `pp-rider`), unlocked later via progression or badges, paired with the
bundled synth tracks.

| Role | Hex | Use |
| --- | --- | --- |
| Twilight indigo zenith | `#16143A` | Night-sky top |
| Violet ridge bands | `#312266`, `#542882` | Layered horizon silhouettes |
| Warm coral-amber horizon | `#FF6B6B` → `#FFD166` | Sunset strip, rim glow |
| Road surface | `#1E2036` | Dark satin charcoal-indigo |
| Glowing edge or centre markings | `#4CE0E8` or `#FFD166` | Subtle lane paint, not neon wireframes |

Constraint: avoid pure neon-on-black wireframe voids. They cause eye fatigue on
30–60 minute rides and flatten elevation and grade cues.

## Shape, silhouette, and secondary-form rules

**Smoothing by default (less obvious polygons):** Apply **smooth shading
(`face.smooth = True`) by default** on authored 3D models. Unsmoothed flat
shading exposes raw triangle grids and makes curved, organic, and heroic
surfaces (riders, fans, animals, foliage, snowdrifts, mountain slopes, and
showcase landmarks) look overly polygonal and dated. Crisp stylized craft comes
from **bold silhouettes, beveled edges, rich surface breakup, and selective
sharp crease edges** (auto-smooth / split normals only on intentional hard
corners, architectural mouldings, or major rock fracture arêtes)—not blanket
flat-shaded triangles everywhere. Paint continuous smooth vertex colours across
curved surfaces instead of per-face random colour jitter that reveals individual
triangles.

**Craftsmanship bar (leave generic low-poly slop behind):** Stylized art does
not mean bare primitive shapes, untextured walls, or visible raw polygons.
Generic "vibe-coded" worlds stop at stacked boxes, smooth cones, and coarse
`subdivisions=1` icospheres. Penguin Pass has real GPU headroom at 1280×800 and
targets **handcrafted secondary form** that rewards both a 300 m vista glance
and a close-up pass from the saddle:
- Beveled stone/timber profiles, stepped plinths, quoins, brackets, exposed
  rafters, recessed lintels, mullions, shutters, roof ridge caps, and grounded
  lived-in details (lanterns, flower boxes, railings, signage, stacked timber)
  on hero architecture.
- Multi-tiered asymmetric foliage clusters with fluted trunks, root buttresses,
  and visible primary + secondary branching—never lollipop blobs.
- Weathering, moss/damp base darkening, mortar relief, bark furrows, and
  natural colour variation so no large wall, cliff, or slope reads as empty
  uniform plastic or chalk.
See the smoothing rule and polygon detail floors in
[blender-assets.md](blender-assets.md).

**Heroic exaggeration — video game, not real life:** Penguin Pass is a ride
game, not a CAD site survey. Push **slightly past literal real-world scale** so
silhouettes read heroically from the saddle and from 300 m+ away—without
cartoon wobble, greasy plastic sheen, crushed black crevices, or clashing neon.
Pair these three levers with the albedo (`0.18..0.88` sRGB) and `COLOR_0`
(`>= 0.55` sRGB) guardrails:

| Lever | Intent | Examples |
| --- | --- | --- |
| **Flare** | Expressive silhouettes and readable edge grammar | Swooping steeper roof pitches and deeper eave overhangs with exposed brackets; sweeping fluted buttress roots on hero trees; bolder kerbs, chamfers, quoins, and boulder shoulders; characterful asymmetry; wind-sculpted trunk leans and dramatic branching instead of shy, boxy, literal proportions |
| **Height** | Grander vertical reach that dwarfs the cyclist | Towering hero trees (e.g. giant 26–44 m redwoods); soaring bell spires and prouder gable peaks; dramatic cliff crags, mesa tiers, and arch undersides that stack above the road ribbon |
| **Contrast** | Stronger form separation while keeping eye comfort | Sunlit upper crowns, roof caps, and ridge snow vs cool-shaded undersides; bolder bark-vs-foliage, masonry-vs-mortar, brick-vs-grout, and timber-vs-plaster steps; warmer lit faces vs cooler shadow temperature—never near-black voids or saturated acid accents |

If a mesh reads like cautious real-life CAD at thumbnail size, exaggerate flare,
height, or contrast one more pass before export.

**Road surfaces** (`asphalt`, stone **cobble**, **brick**, **gravel**, **dirt**):
stylized road textures are tactile world surfaces, not raw photographic overlays
and not flat grey ribbons. They carry **readable** stone, brick, or aggregate
shapes with clear mortar, rut, or packing contrast, broad normal-map relief, and
subtle roughness variation (slightly smoother worn wheel tracks vs rougher
shoulders, plus wet sheen in rain)—still visual hierarchy layer 3 so the rider
stays unmistakable. Keep relief broad enough to stay calm at 20–75 km/h on 800p
without high-frequency noise shimmer.

**Water (rivers, creeks, lakes, waterfalls, and shorelines):** water must read
as **wet, depth-rich water**, not flat matte paint. Build on Mobile `DEPTH`-driven
shoreline colour bands (translucent turquoise/jade shallows deepening to rich
channel colour), organic shoreline foam hugging cut banks and bridge piers,
subtle animated downstream flow and ripple relief, grazing sky fresnel, and
controlled sun glints (distance-faded so distant lakes do not sparkle-boil at
800p). Ground water edges with damp darkened banks, submerged cobbles, reeds,
and bank boulders, and soften waterfall plunges with airy, depth-blended mist
and aerated spray flecks that never obscure the road or HUD.

**Rocks, cliffs, and peaks:** broad cleaved geological planes, stratified
ledges, and sweeping arêtes with beveled ridges, smooth shading across
continuous faces/snowfields, selective sharp creases on true fracture edges
(`~40°–55°` split angle), and subtle weathered/mossy colour and roughness
breakup so rock reads monumental and tactile rather than blobby or flat.

**Trees and foliage:** readable multi-tiered silhouettes from 10 m to 350 m.
Sculpted `subdivisions=2` multi-cluster broadleaf crowns with visible branching,
dense scalloped solid-mesh conifer tiers with sunlit/shaded depth, and lush
multi-lobe bushes with woody base stems—never coarse 4-blob puffs or hair-thin
alpha cards that shimmer at 800p.

**Wind-blown trees & directional flora:** when a biome uses wind-sculpted
silhouettes (flagged coastal pines, wind-sheared shade crowns, fjord spruces,
timberline krummholz, or wind-laid marram grass), every specimen in that zone
must lean with **one coherent prevailing wind direction** rather than spinning
360° via `random_yaw: true`. Author multiple distinct wind-blown variants all
flagged along the same canonical leeward axis (`+X`, wind from `-X`), pair them
with scale variation, and align their scatter layer to the prevailing wind
(`random_yaw: false`, or tight natural jitter `<= ±15°` around a shared wind
bearing). See [blender-assets.md](blender-assets.md#wind-blown-flora-orientation).

**Architecture and crossings:** grounded buried plinths and descending doorway
sub-stairs, deep roof overhangs with real slab thickness and exposed
framing/brackets, recessed openings with mullions and shutters, chamfered
stonework, differentiated trim/metal/glass materials, and legible mid-tone
weathering.

**Terrain and horizon:** smooth, predictable roadbed within the riding corridor.
Rich ecological colour and normal breakup across meadows, farmland plots, scree,
snow sastrugi, and damp hollows—with restrained roughness contrast where it
helps light read terrain slope—stepping back cleanly into layered haze and
sculpted horizon massifs.

**Rider and arcade elements:** `pp-rider` keeps crisp kit panels and satin
frame/component PBR highlights so the rider anchors layer 2. Arcade fish
collectibles (`pp_fish` and `pp_fish_gold`) use sculpted faceted origami meshes
shaded with a translucent, Fresnel-lit glowing glass override in
`crates/pp-godot/src/fish.rs` (backed by HDR-only bloom above `1.30` in
`WorldEnvironment`) so pickups feel light and ethereal against grounded world
scenery. Segment arches stay graphic, architectural, and palette-matched rather
than clashing neon cartoons.

## Material and lighting contract (Blender ↔ Godot)

### Current engine baseline vs. target contract

Be aware of what the engine currently enforces versus what new visual slices are
authorized to unlock:

- **Current baseline:**
  - `crates/pp-godot/src/assets.rs` (`tune_prop_materials`) currently forces
    `SpecularMode::DISABLED`, `metallic = 0.0`, `specular = 0.0`, and
    `roughness >= 0.96` on loaded static props (`load_gltf`). Hero bike/rider loads (`rider_part_prop`) already preserve
    Blender PBR roughness and metallic.
  - `crates/pp-godot/src/world/terrain.rs` (`TERRAIN_SHADER`) currently declares
    `specular_disabled`. `godot/shaders/river_water.gdshader`
    uses `specular_schlick_ggx`, roughness `0.12–0.30`, animated ripple normals,
    distance-faded sun glints, calm depth-gated `SCREEN_TEXTURE` shallow
    refraction with damp-bank darkening, and Mobile `DEPTH` shoreline bands and
    organic foam.
  - `crates/pp-atmosphere/src/lib.rs` drives directional sun/moon lighting,
    procedural gradient sky, volumetric clouds, fog, and aerial perspective.
- **Target contract (what assets and upcoming visual slices build toward):**
  - **Drop the universal full-matte clamp.** Author honest stylized PBR
    materials in Blender glTFs (per-surface roughness, metallic, and optional
    normal/roughness maps) rather than forcing `roughness = 0.96, specular = 0`
    across every noun.
  - Upcoming engine/shader slices are explicitly authorized to relax
    `tune_prop_materials` so props honour authored roughness, metallic, and
    normal maps (with sane anti-plastic guardrails rather than disabling
    specular outright), and to add controlled specular/roughness response to
    water, roads, and terrain where it reveals form without 800p shimmer.
  - Until the `tune_prop_materials` slice lands, continue ensuring primary
    readability holds in albedo contrast and geometric relief so props look good
    both today and once specular/roughness unlocks.

### Stylized PBR roughness and metallic bands

Use material contrast deliberately so wood, stone, plaster, iron, glass, and
water feel distinct in sunlight without slipping into wet plastic:

| Surface family | Target roughness | Metallic | Notes |
| --- | --- | --- | --- |
| Lime plaster, adobe, dry thatch, foliage crowns, dry soil | `0.80 – 0.94` | `0.0` | Soft matte-diffuse; foliage may use `LAMBERT_WRAP` for lush sunlit penetration |
| Dry granite, sandstone, ashlar masonry, tree bark, raw weathered timber | `0.72 – 0.88` | `0.0` | Broad normal relief and subtle crevice darkening; catches soft directional turn |
| Satin painted wood, glazed roof tiles, damp/mossy rock, worn cobble/asphalt tracks, snow crust | `0.45 – 0.70` | `0.0` | Subtle grazing sheen that reveals curvature and weather without looking greasy |
| Forged iron, weathered copper, brass finials, steel bridge trusses | `0.38 – 0.65` | `0.60 – 0.90` | Restrained metallic highlight; avoid noisy mirror chrome at 800p |
| Architectural window glass | `0.18 – 0.35` | `0.0` | Warm painted interior tone + subtle sky reflection, never an empty black square |
| Water (rivers, lakes, ponds) | `0.12 – 0.30` | `0.0` | Depth bands, shoreline foam, animated ripple normals, sky fresnel, distance-faded sun glints |
| Rider & bike (`pp-rider` / `rider_part_prop`) | `0.25 – 0.85` | Frame/parts as authored | Satin painted frame, metallic drivetrain, crisp matte/satin kit fabrics |

### Albedo, vertex AO, and textures

- **Albedo bounds:** keep prop texture sRGB luminance roughly `0.18..0.88`. Dark
  wood, iron, and basalt stay `>= 0.18` so shadows never crush them to a black
  hole. Snow and pale plaster stay `<= 0.90` so sunlit highlights hold form.
- **Vertex colour AO (`COLOR_0`):** glTF exports linear `COLOR_0`. Keep painted
  sRGB AO at `>= 0.55–0.66` (`>= 0.27` linear) so shaded bases, eaves, and
  inner crowns stay rich and colour-tinted rather than turning black.
- **Textures & detail maps:** author stylized painterly or procedural surface
  textures—stone courses, mortar joints, weathered timber grain, plaster troweling,
  bark fissures, strata bands, moss/age breakup—paired with optional broad
  **normal maps** and **roughness maps** when they improve form readability.
  Standard tileable maps stay `512×512` (up to `1024×1024` for hero architecture
  and road decks). Raw unedited high-frequency photographic scans that repeat
  visibly or shimmer at `1280×800` remain out. Name tileable textures in
  `godot/assets/penguin-pass/textures/` after the **surface material**
  (`<material>_<variant>.png` or canonical `mat_*.png`), never after an
  individual building or prop, and reuse existing material PNGs before creating
  new ones (see [blender-assets.md](blender-assets.md#textures)).
- **Preview rule:** inspect every Blender prop under neutral daylight, then
  in-game with `./x shots` (see [blender-assets.md](blender-assets.md)).

## Current state vs. target (migration map)

The shipped flagship is the Penguin Pass overhaul ([course.md](course.md));
world-building retrospectives and architecture live in
[course-lessons.md](course-lessons.md) and [world-building.md](world-building.md).
Future rider and bike variety (human builds, unlockable character riders, and
bike frame classes) is scoped in [rider-direction.md](rider-direction.md).

| Area | Current status | Next step to reach craft target |
| --- | --- | --- |
| UI ([ui.md](ui.md)) | Aligned (`ink` / `snow` / `sun` palette) | None for 3D world polish |
| Rider (`pp-rider`) | Aligned silhouette and PBR highlights (`rider_part_prop` preserves roughness/metallic) | Expand builds, character riders, and frame variants per [rider-direction.md](rider-direction.md); rider look work goes to Grok 5 (`grok-5-beta-high`) |
| Prop material pipeline (`assets.rs` `tune_prop_materials`) | Currently clamps all non-rider props to `SpecularMode::DISABLED`, `metallic = 0`, `roughness >= 0.96` | Lift blanket matte clamp to honour authored glTF roughness, metallic, and normal maps with anti-plastic floors |
| Architecture & landmarks (`pp_hut`, `pp_bridge`, village/arroyo/jungle kits) | Grounded silhouettes and buried plinths; authored under the old full-matte lock | Upgrade material differentiation (iron, glass, timber, roof tile, damp stone), normal relief, and lived-in secondary trim on revision passes |
| Foliage & trees (`pp_pines`, `pp_redwoods`, `pp_foliage`, `pp_jungle`, shrubs) | Solid opaque buried-root silhouettes with zero alpha-card shimmer | Enrich secondary branching, bark/crown surface breakup, and sunlit/shaded canopy depth |
| Water (`river_water.gdshader`, `waterfall_spray.gdshader`) | Aligned wet Mobile shader (`specular_schlick_ggx`, roughness `0.12–0.30`, animated ripple `NORMAL_MAP`, distance-faded sun glints, calm depth-gated `SCREEN_TEXTURE` shallow refraction with damp-bank darkening, Mobile `DEPTH` bands and organic foam), soft-depth `GPUParticles3D` waterfall mist and spray droplets on `pp_waterfall` landmarks (`G9c`), and terrain-only Mobile `Decal` damp bank collars (`BankDecals`, `<= 8` per surface) hugging lake and river shorelines above the waterline (`G9d`) | Optional hero-lake reflection probe (`G9e`) only if fresnel/glints ever ask for it |
| Terrain (`TERRAIN_SHADER`) | Procedural colour-graded shader (`diffuse_burley, specular_disabled`) with biome macro variation, triplanar cliffs, sastrugi snow, furrowed farmland, cloud shadows, and two-stage haze | Deepen ecological breakup, rock/turf transitions, and restrained roughness/light response (snow crust, damp rock, scree) without 800p shimmer |
| Road surfaces (`road_*`, `trail_*`) | Clean anti-tiled asphalt (`road_asphalt.gdshader`: normal relief, subtle wheel-track sheen, crisp AA markings, biome-synced gravel verge, native wet puddles, and rare 500 m–1.5 km `road_asphalt_stamps` wear textures) and stylized decks (`road_stylized.gdshader`: cobble, brick, gravel, dirt, Mayan flagstone) with native wetness | Tune per-biome contrast in `./x shots` as new routes land |
| Sky & atmosphere (`pp-atmosphere`) | Procedural gradient sky, volumetric `Clouds` dome, `CloudWisps` valley mist, celestial sun/moon/stars | Tune per-time-of-day light temperature, fill contrast, and haze balance so form reads crisply across all weather stages |
| Scatter flora (`pp_*`) | All third-party scatter packs removed; unified CC0 `pp_*` flora with buried roots | Keep new biome scatter on the unified `pp_*` contract while raising secondary form and material richness |
| Horizon silhouettes | Sculpted Blender alpine massifs + `pp_mount_penguin`; procedural desert mesa/volcano | Optionally upgrade desert mesa/volcano to layered Blender silhouettes with stratified detail |
| Arcade props (`pp_fish`, `pp_segment_arch`, `pp_finish_arch`) | Translucent Fresnel glass `pp_fish`; architectural stone/timber gantries | Optional biome-specific segment arch variants with differentiated wood/stone/metal materials |

## Asset and scene review checklist

Apply to the finished Blender preview and `./x shots` frame before adding a row
to the matching family file under `godot/assets/manifests/` or a theme JSON.
A first draft shown to the user does not need to pass it.

1. **Silhouette & secondary form:** reads boldly at thumbnail size and at
   1280×800 in motion, and holds up close to the rider with genuine secondary
   craft (bevels, trim, branching, overhangs, strata)—never bare primitives,
   coarse blobs, or hair-thin single-pixel shimmer.
2. **Material identity & light response:** distinct surfaces read differently in
   sunlight (chalky plaster vs weathered wood vs cleaved stone vs forged iron vs
   glass vs wet water)—neither flat uniform chalk everywhere nor greasy plastic
   sheen.
3. **Tactile surface breakup without shimmer:** authored grain, weathering,
   mortar/bark detail, or normal relief breaks up flat planes while staying calm
   at 20–75 km/h on 800p (no noisy raw photo-scan boil or obvious tile seams).
4. **Stylized, not uncanny:** stays cohesive with `pp-rider` and the `pp_*`
   world family; no hyper-real uncanny clashes and no uncurated mixed
   third-party pack styles.
5. **Albedo range & vertex AO:** darkest painted surface `>= ~0.18` sRGB
   luminance, brightest `<= ~0.90` outside deliberate snow or markings; `COLOR_0`
   darks `>= ~0.55` sRGB (`>= 0.27` linear) so shaded crevices stay rich, never
   crushed black.
6. **Palette & atmosphere:** hues sit in the active biome table (or Outrun table
   when that course ships); no off-theme acid neon or muddy grey; distant layers
   take aerial haze and cool (or twilight) shadow tint.
7. **Hierarchy:** HUD and rider/bike win over road; road reads cleanly over
   foreground props; foreground props win over midground terrain; sky and haze
   stay lowest local contrast.
8. **Consistency & smoothing:** smooth shading applied by default with selective
   sharp creases only on intentional hard edges (architectural corners, primary
   rock arêtes, trim seams), outward normals (`0` inverted closed shells), and
   no raw triangle-grid confetti or per-face random colour jitter on curved
   surfaces.
9. **Road-corridor clearance:** non-spanning landmarks and scatter stay clear of
   the road centreline (`7.5 m + footprint_radius_m * scale` rural; `3.8 m` for
   snug urban town kits); horizon meshes stay strictly outside the course
   bounding radius; sloped bridges/viaducts align flush with the road surface.
10. **Slope grounding & detail floor:** every hillside prop carries buried
    roots, bedrock skirts, masonry footings, and descending doorway sub-stairs
    below `Z = 0` per [blender-assets.md](blender-assets.md)
    (`origin_at_base: false`, `lift_m: 0.0`) with zero floating on 35° slopes,
    and meets or exceeds the polygon & craftsmanship floors in
    [blender-assets.md](blender-assets.md).
11. **Heroic flare, height, and contrast:** expressive, confident proportions
    that read from the saddle and from 300 m+ away—not timid real-world CAD.
