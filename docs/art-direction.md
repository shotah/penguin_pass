# Art direction

The visual north star is **Stylized Graphic Travel-Poster**: matte colour bands,
crisp simplified silhouettes, layered atmospheric depth, cool shadows, and zero
photorealistic texture noise. The look sits in the family of *Firewatch* and
*Art of Rally*.

Indoor rides last 30–90 minutes on a Steam Deck (1280×800) or a 1080p TV. The
game runs Godot 4.7's mobile renderer. Calm readability, eye comfort, and strong
silhouette separation beat high-frequency detail or semi-realism.

[ui.md](ui.md) owns the 2D interface system. [blender-assets.md](blender-assets.md)
owns the Blender-to-Godot mesh pipeline. This document owns how the 3D world
looks.

## Visual targets

These files are **2D visual targets, not screenshots of the current game** (same
convention as [ui.md](ui.md)).

![Alpine morning day](img/art/concept-alpine-day.jpg)

Matte colour bands on meadow and rock, cool gradient sky, stepped ridge haze,
cool slate shadows, quiet dark road, rider as the brightest accent.

![Alpine golden hour](img/art/concept-alpine-golden.jpg)

Warm horizon wash into cool zenith, golden sunlit slopes against deep pine
silhouette, layered aerial perspective, road still low-contrast charcoal.

![Desert day](img/art/concept-desert-day.jpg)

Pale sky and desert haze, terraced mesa facets, sunlit sandstone vs canyon shadow,
muted sage mid-values, road and rider contrast against warm ground.

![Desert sunset](img/art/concept-desert-sunset.jpg)

Twilight sky bands (indigo → violet → coral horizon), rim-lit cliffs, deep
plum-indigo shadows, rider legibility on the satin dark road.

![Jungle day](img/art/concept-jungle-day.jpg)

Teal-to-seafoam sky, stepped jade-mist karst spires and twin-fang peak,
buttress-rooted kapok canopy, carved ruin stone, laterite verges with restrained
terracotta blooms, jade river, rider clear on the quiet dark road.

![Jungle golden hour](img/art/concept-jungle-golden.jpg)

Cerulean zenith into mango-amber horizon mist, backlit karst silhouettes,
sun-grazed olive crowns and palm-thatch stilt houses over turquoise shallows,
cool slate-indigo road shadows keeping the cyclist legible.

## Principles

1. **Matte colour blocks over photoreal grit.** Surface character comes from
   broad facets, soft gradients, and restrained stylized textures—not photographic
   scans.
2. **Atmospheric depth in clean bands.** Distant ridges and mesas step back
   smoothly into the horizon mist colour; shadows carry cool sky or twilight tint,
   never dead grey-black.
3. **Rider and road read first.** The road is a calm matte charcoal stage; the
   cyclist carries the highest local contrast and accent saturation so they stay
   legible for an hour straight and clear of the bottom HUD console.
4. **One silhouette family.** Terrain, rocks, trees, architecture, rider, and
   arcade props share crisp, intentional geometry—no mixing photo ground with
   cartoon props or noisy third-party packs.
5. **Built for 800p and motion.** Bold forms and generous minimum feature thickness
   prevent shimmering or aliasing at Steam Deck resolution while moving at
   20–75 km/h.

### Not this

| Avoid | Why | Do instead |
| --- | --- | --- |
| Photorealistic tiled ground, grass, gravel textures | High-frequency noise clashes with matte props; tiles pop under motion | Matte colour-graded ground shader, soft macro variation, aerial depth bands |
| Photoreal cloud HDR panoramas (`kloppenheim_06_puresky`) | Soft photographic clouds fight graphic silhouettes | Procedural gradient sky; optional stylized graphic clouds |
| Glossy or specular plastic prop surfaces | Breaks the matte travel-poster contract | Full matte: `roughness >= 0.96`, specular off (see Material contract) |
| High-frequency thin foliage cards, hair-thin stalks | Shimmer and alias at 800p at ride speed | Bold tiered clumps; minimum readable thickness on fronds and sage |
| Crushed near-black wood or stone, blown-out snow | Loses form in shade; hurts long-session comfort | Keep albedo luminance in `0.18..0.88`; cool-tinted shadows |
| Uncurated mixed third-party asset packs | Mixed saturation and silhouette grammar | Replace gradually with `pp_*` meshes that match this guide |

## Visual hierarchy (value and saturation)

Front to back. Higher layers may use more local contrast and accent saturation.

| Layer | Role |
| --- | --- |
| 1. HUD and menus | [ui.md](ui.md): `ink` `#0B1220`, `snow` `#F4F8FF`, `sun` `#FFD166`, seven-step effort ramp |
| 2. Rider and bike | `pp-rider`: highest local contrast; dark navy, white, orange kit; glacier-blue frame; satin bike highlights allowed |
| 3. Road and verge | Matte charcoal `#343A42`–`#404752`, low saturation, crisp off-white markings `#E8ECF2`, soft blended shoulder |
| 4. Foreground props and landmarks | Mid-value, medium saturation, crisp faceted planes: `pp_rocks`, `pp_hut`, `pp_bridge`, `pp_pines`, stylized grass and sage |
| 5. Midground terrain | Lower saturation and frequency than foreground props; broad colour-graded slopes by altitude and slope |
| 6. Horizon peaks, haze, and sky | Lowest contrast; stepped atmospheric depth bands melting into the horizon gradient |

## Biome palettes

sRGB hex targets for `godot/themes/*.json`, `crates/pp-world/src/atmosphere.rs`, and
Blender prop textures. Tune in engine and `./x shots`; tables are the design
intent.

### Alpine (`alpine.json`) — morning day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#3B6D8C` | Upper sky gradient |
| Sky horizon | `#9DBAC8` | Lower sky, distant cool wash |
| Distant ridge haze | `#7B99B0` | Far mountains, aerial perspective |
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
| Cool shadow tint | `#344761` | Shaded slopes, undersides |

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
| Sky zenith | `#8EB0CC` | Upper desert sky |
| Sky horizon | `#E8D7C3` | Warm pale horizon |
| Desert haze | `#DFC6AE` | Mid-distance dust |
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
| Sky zenith | `#4A7CB0` | Clear farmland sky |
| Sky horizon | `#E6DEC8` | Warm hazy horizon |
| Golden haze | `#D5CEBA` | Distance over fields |
| Ripe wheat | `#D6A648` | Crop strips |
| Warm stubble | `#C4A566` | Cut field, paths |
| Olive pasture | `#5D7A42` | Grazing green |
| Hedgerow green | `#3B6136` | Lines, windbreaks |
| Barn red | `#9E3E34` | Farm buildings |
| Weathered timber | `#8C6A4A` | Fences, sheds |

### Jungle (`jungle.json`) — day

| Role | Hex | Use |
| --- | --- | --- |
| Sky zenith | `#2B748C` | Upper tropical sky gradient |
| Sky horizon | `#B4DCCB` | Luminous seafoam mist at horizon |
| Distant karst haze | `#7CB0A2` | Mid- and far-distance jade-teal valley veil |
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
| Cool shadow tint | `#254A54` | Humid blue-teal ambient shadow fill |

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

### Hidden unlockable course: Outrun / Synthwave (planned)

Design intent: same silhouette and geometry grammar (faceted mountains, clean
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

## Shape, silhouette, and detail rules

**Smoothing by default (less obvious polygons):** Apply **smooth shading
(`face.smooth = True`) by default** on authored 3D models. Unsmoothed flat
shading exposes raw triangle grids and makes curved, organic, and heroic
surfaces (riders, fans, animals, foliage, snowdrifts, mountain slopes, and
showcase landmarks) look overly polygonal and dated. Stylized graphic
travel-poster art gets its crisp look from **bold silhouettes, clean matte
colour bands, beveled edges, and selective sharp crease edges** (auto-smooth /
split normals only on intentional hard corners, architectural mouldings, or
major rock fracture arêtes)—not blanket flat-shaded triangles everywhere.
Paint continuous smooth vertex colours across curved surfaces instead of
per-face random colour jitter that reveals individual triangles.

**Craftsmanship bar (a step above generic low-poly):** Stylized graphic art does
not mean bare primitive shapes or visible raw polygons. Generic "vibe-coded"
games stop at stacked boxes, smooth cones, and 4–5 coarse `subdivisions=1`
icospheres; Penguin Pass aims a clear tier higher—closer to *Firewatch* or
*Art of Rally* hero assets. We have substantial GPU headroom at 1280×800, so
invest polygons and smooth shading into **sculptural readability**: smooth
curved silhouettes with subtle chamfered edges and beveled stone/timber
profiles, multi-tiered asymmetric foliage clusters with visible primary +
secondary branching, layered architectural trim (quoins, brackets, rafters,
recessed lintels, mullions), and organic variation. Keep forms crisp and graphic
without falling back to toy primitives or distracting flat-shaded polygon grids.
See the smoothing rule and polygon detail floors in
[blender-assets.md](blender-assets.md).

**Heroic exaggeration — video game, not real life:** Penguin Pass is a ride
game, not a CAD site survey. Existing `pp_*` props are clean and grounded, but
authors should push **slightly past literal real-world scale** so silhouettes
read heroically from the saddle and from 300 m+ away—without cartoon wobble,
plastic sheen, crushed black crevices, or clashing neon. Three levers, always
paired with the matte travel-poster guardrails (`0.18..0.88` sRGB albedo
luminance, `COLOR_0 >= 0.55` sRGB AO, full matte `roughness >= 0.96`):

| Lever | Intent | Examples |
| --- | --- | --- |
| **Flare** | Expressive silhouettes and readable edge grammar | Swooping steeper roof pitches and deeper eave overhangs with exposed brackets; sweeping fluted buttress roots on hero trees; bolder kerbs, chamfers, quoins, and boulder shoulders; characterful asymmetry; wind-sculpted trunk leans and dramatic branching instead of shy, boxy, literal proportions |
| **Height** | Grander vertical reach that dwarfs the cyclist | Towering hero trees (e.g. giant 26–44 m redwoods); soaring bell spires and prouder gable peaks; dramatic cliff crags, mesa tiers, and arch undersides that stack above the road ribbon |
| **Contrast** | Stronger separation while staying in-band matte | Sunlit upper crowns, roof caps, and ridge snow vs cool-shaded undersides; bolder bark-vs-foliage, masonry-vs-mortar, brick-vs-grout, and timber-vs-plaster steps; warmer lit faces vs cooler shadow temperature—never near-black voids or saturated acid accents |

If a mesh reads like cautious real-life CAD at thumbnail size, exaggerate flare,
height, or contrast one more pass before export.

**Road surfaces** (`asphalt`, stone **cobble**, **brick**, **gravel**, **dirt**):
stylized road textures are part of the world, not a photographic overlay. They
carry **readable** stone, brick, or aggregate shapes with clear mortar, rut, or
packing contrast at matte mid-values—still visual hierarchy layer 3 (road and
verge; the rider stays layer 2). Use restrained normal-map relief (broad facets
and courses, not micro-grit) so the deck stays calm at 20–75 km/h on 800p without
high-frequency noise shimmer. Asphalt stays low-saturation charcoal like today's
ribbon; alternate surfaces swap albedo/normal pairs while keeping the same matte
contract as props.

**Rocks, cliffs, and peaks:** broad cleaved geological planes and sweeping
arêtes with beveled ridges, smooth shading across continuous faces/snowfields,
and selective sharp creases on true fracture edges (`~40°–55°` split angle) so
rock reads monumental rather than noisy with raw triangle grids. No blobby
unstructured spheres or micro-displacement.

**Trees and foliage:** readable multi-tiered silhouettes from 10 m to 350 m.
Sculpted `subdivisions=2` multi-cluster broadleaf crowns with visible branching,
dense scalloped solid-mesh conifer tiers, and lush multi-lobe bushes with woody
base stems—never coarse 4-blob puffs or hair-thin alpha cards that shimmer at
800p.

**Architecture and crossings:** grounded buried plinths, deep roof overhangs
with real slab thickness and exposed framing/brackets, recessed openings with
mullions and shutters, chamfered stonework, and legible mid-tone contrast. Use
`pp_hut`, `pp_start_arch`, and `pp_bridge` as reference.

**Terrain and horizon:** smooth, predictable roadbed within the riding corridor.
Crisper faceted or terraced slopes and stepped horizon peaks beyond it.

**Rider and arcade elements:** `pp-rider` keeps crisp flat-colour panels with
subtle sheen on bibs and frame. Arcade fish collectibles (`pp_fish` and
`pp_fish_gold`) use sculpted faceted origami meshes shaded with a translucent,
Fresnel-lit glowing glass override in `crates/pp-godot/src/fish.rs` (backed by
HDR-only bloom above `1.25` in `WorldEnvironment`) so pickups feel light and
ethereal against matte world scenery. Segment arches stay graphic and
palette-matched rather than clashing neon cartoons.

## Material and lighting contract (Blender ↔ Godot)

Current engine behaviour (do not contradict in authored assets):

- `crates/pp-godot/src/assets.rs` (`tune_prop_materials`) sets
  `SpecularMode::DISABLED`, `metallic = 0.0`, `specular = 0.0`,
  `roughness >= 0.96` on all loaded glTF props.
- `crates/pp-godot/src/world/terrain.rs` (`TERRAIN_SHADER`) uses
  `render_mode diffuse_burley, specular_disabled`.
- `crates/pp-world/src/atmosphere.rs` drives sun, procedural sky, fog, and aerial
  perspective.

**Albedo bounds:** keep prop texture sRGB luminance roughly `0.18..0.88`. Dark
wood and basalt stay `>= 0.18` so matte lighting never crushes them to a black
hole. Snow and pale plaster stay `<= 0.90` so highlights hold form.

**Vertex colour AO (`COLOR_0`):** glTF exports linear `COLOR_0`. Keep painted sRGB
AO at `>= 0.55–0.66` (~`0.17+` linear) so shaded bases and inner crowns stay rich
rather than turning black.

**Texture rule:** subtle low-frequency stylized grain, stone courses, strata
bands, or soft colour gradients at 512×512 (or 1K max for hero architecture). No
raw photoreal photographs. Name tileable textures in
`godot/assets/penguin-pass/textures/` after the **surface material**
(`<material>_<variant>.png`), never after the individual building or prop, and
reuse existing material PNGs before creating new ones (see
[blender-assets.md](blender-assets.md#textures)).

**Preview rule:** inspect every Blender prop under neutral matte daylight, then
in-game with `./x shots` (see [blender-assets.md](blender-assets.md)).

## Current state vs. target (migration map)

The shipped flagship is the 16.5 km Penguin Pass overhaul ([course.md](course.md));
world-building retrospectives and architecture live in
[course-lessons.md](course-lessons.md) and [world-building.md](world-building.md).
Future rider and bike variety (human builds, unlockable character riders, and
bike frame classes) is scoped in [rider-direction.md](rider-direction.md).

| Area | Current status | Next step to match target |
| --- | --- | --- |
| UI ([ui.md](ui.md)) | Matches (`ink` / `snow` / `sun` palette) | None for 3D polish |
| Rider (`pp-rider`) | Matches silhouette and flat-colour style | Keep kit accents in hierarchy band 2 |
| Original Blender props (`pp_rocks`, `pp_hut`, `pp_bridge`, `pp_water`) | Mostly aligned | Tune textures toward restrained matte bands |
| Conifers (`pp_pines`) | Aligned — solid matte scalloped tiers (`pp_pine_1`–`pp_pine_8`, `alpha_cutout: false`, buried roots) plus distant `pp_forest_clump_pine_*` layers | None for bough-card removal; tune crown contrast against terrain as biomes evolve |
| Sky | Aligned — all built-in themes (`alpine`, `desert`, `farmland`, `jungle`) set `"panorama": "none"`, using the procedural gradient sky plus the volumetric `Clouds` dome and `CloudWisps` valley mist (`kloppenheim_06_puresky_2k.hdr` remains catalogued in `godot/assets/manifests/ground.json` unused) | Tune sky and cloud palette curves per time-of-day stage; retire the unused `sky_morning` HDR in a future asset cleanup |
| Terrain (`TERRAIN_SHADER`) | Aligned — procedural matte colour-graded shader (`diffuse_burley, specular_disabled`) with biome macro variation, triplanar cliffs, sastrugi snow, furrowed farmland, drifting cloud shadows, and two-stage ridge/valley haze (no tiled photo ground textures sampled) | Tune per-biome palette and haze balance in `./x shots`; retire unused legacy ground photo maps from `third_party/` in a future asset cleanup |
| Scatter flora (`pp_*`, formerly Quaternius / Kenney) | Aligned — all third-party 3D scatter packs are removed; `alpine`, `desert`, `farmland`, and `jungle` scatter only original CC0 `pp_*` trees, tufts, shrubs, flowers, rocks, wheat, cacti, and distant forest clumps | None for pack replacement; keep new biome scatter kits on the same matte, buried-root `pp_*` contract |
| Deadwood scatter | Stylized `pp_dead_tree_*` and `pp_dead_bush_*` (`pp_deadwood.py`) ship on `alpine.json`, `desert.json`, and `farmland.json` | Tune desert/alpine deadwood density and palette against terrain matte bands |
| Horizon silhouettes (alpine massifs & Mount Penguin; desert mesa & volcano) | Alpine aligned — annular ridged base range (`128 × 24`), two depth rings of sculpted `pp_massif_*` peaks, and rebuilt `pp_mount_penguin` ship; desert still uses procedural banded mesa and smoking volcano cone (farmland stays open sky) | Optionally replace procedural desert mesa/volcano with layered Blender silhouettes matching the alpine massif grammar |
| Jungle biome kit ([jungle-kit.md](jungle-kit.md)) | In progress — sky gradient and initial `pp_jungle_*` trees ship; ground shader (`alpine_meadow`), horizon (`ridge`), and landmarks are not yet jungle-specific | Complete the kit per [jungle-kit.md](jungle-kit.md) (revised trees, canopy clumps, karst cliffs and massifs, understory, mangrove dock pair, stilt and ruin landmarks, `jungle_canopy` ground shader, and snow-free karst horizon) |
| Arcade props (`pp_fish`, `pp_segment_arch`, `pp_finish_arch`) | Aligned — faceted origami `pp_fish` / `pp_fish_gold` use the translucent Fresnel glass shader (`FISH_SHADER`) in glacier / `sun` / `ember`; Blender gantries use `ink` / `snow` / `sun` / `ember` | Optional biome-specific segment arch variants beyond the alpine stone/timber gantry |

## Asset and scene review checklist

Apply to every Blender preview and `./x shots` frame before adding a row to the
matching family file under `godot/assets/manifests/` or a theme JSON.

1. **Silhouette:** reads clearly at thumbnail size and at 1280×800 in motion; no
   hair-thin spokes or single-pixel edges.
2. **Matte:** no visible specular hit or plastic sheen on rock, wood, or ground
   (bike frame sheen on the rider is allowed).
3. **Albedo range:** darkest painted surface not below ~`0.18` sRGB luminance;
   brightest not above ~`0.90` except deliberate snow or markings.
4. **Vertex AO:** `COLOR_0` darks not below ~`0.55` sRGB where the mesh should
   still read as coloured, not void.
5. **Palette:** hues sit in the active biome table (or Outrun table when that
   course ships); no off-theme neon or grey mud.
6. **Hierarchy:** rider and road win over props; props win over midground terrain;
   sky and haze stay lowest contrast.
7. **Atmosphere:** distant objects take haze and cool (or twilight) shadow tint;
   no dead `#000000` fill in crevices.
8. **Consistency & smoothing:** smooth shading applied by default with less
   obvious polygons—selective sharp creases only on intentional hard edges
   (architectural corners, primary rock arêtes, beak/trim seams), no raw
   triangle-grid faceting or per-face random colour jitter on curved or heroic
   surfaces, and no photoreal photo texture on the same scatter tile as a
   graphic prop.
9. **Road-corridor clearance:** non-spanning landmarks and scatter must never
   encroach within `7.5 m + footprint_radius_m * scale` of the road centreline
   (`4.5 m` ribbon half-width + `3.0 m` verge margin); distant backdrop meshes
   (like the alpine horizon amphitheatre) must stay strictly outside the course
   bounding radius; sloped bridges/viaducts must align their pitch flush with
   the road surface.
10. **Slope grounding & detail floor:** every hillside prop (trees, bushes,
    rocks, cliffs, buildings, walls, fences, arches, markers) must carry buried
    roots, bedrock skirts, or masonry footings below `Z = 0` per the table in
    [blender-assets.md](blender-assets.md) (`origin_at_base: false`,
    `lift_m: 0.0`) with zero floating edges on 35° slopes, and every asset must
    meet the raised polygon & craftsmanship floors in
    [blender-assets.md](blender-assets.md) (sculpted multi-cluster foliage,
    chamfered profiles, layered trim/branching—never bare primitive or
    `subdivisions=1` toy blobs).
11. **Heroic flare, height, and contrast:** silhouette reads boldly at thumbnail
    and at 300 m—not timid real-world CAD. Steeper roofs, deeper overhangs, taller
    hero verticals, and stronger sunlit-vs-shade value separation within matte
    albedo and `COLOR_0` bounds.