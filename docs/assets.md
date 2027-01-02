# Art assets

The 3D library is the original Penguin Pass `pp_*` kit in
`godot/assets/penguin-pass/`, plus CC0 ground and road surface textures from
Poly Haven and ambientCG and one morning sky. No third-party 3D meshes ship in
the game anymore.
Visual style and palette standards are in [art-direction.md](art-direction.md).
Everything in `godot/assets/` was loaded in Godot 4.7.2 on this machine.
The asset catalog lives in `godot/assets/manifests/*.json`. Each family file is
`{ "assets": [ ... ] }` with the same row shape as before. `Catalog::load` in
`crates/pp-godot/src/assets.rs` scans that directory in sorted filename order,
concatenates `assets`, and builds one in-memory id table. Duplicate ids across
files fall back to an empty catalog.
Landmark layouts live in `godot/kits/<id>.json`. Each kit has static
`props` (manifest mesh ids in landmark-local metres) and optional `ops`
parsed in `pp-place` (`KitOp`: fence and wall runs, pens, tiled segments,
`connect_road` / `connecting_road`, wheat and reed clusters, `paving_prop`,
`herd`, `crowd`). Optional placement metadata on the kit root sets road-spanning
behaviour (`spans_road`), child-prop corridor clearance (`clearance_m`), and
level pad radius (`pad_radius_m`). Omitted fields keep rural defaults (no span,
rural clearance, no pad). Godot spawns props then runs ops through the same
placer helpers the legacy composers used.

## Family manifest files

Rows are split by asset family under `godot/assets/manifests/`. Paste a new mesh
into the file that owns its id:

| File | Owns |
| --- | --- |
| `ground.json` | Ground, road, and trail textures; sky |
| `trees.json` | `tree*` scatter ids and `forest_clump` |
| `rocks.json` | Rocks, cliffs, massifs, `pp_mount_penguin`, `pp_desert_arch` |
| `undergrowth.json` | Grass, bush, flower, wheat, cactus, foliage |
| `road.json` | Bridges, galleries, water kit, road props, arches |
| `cast.json` | Bikes, riders, fans, animals, fish |
| `alpine.json` | Alpine village, pass landmarks, fences, hut, snow/road furniture |
| `millbrook.json` | Millbrook shops, quay, paving, street furniture |
| `oldtown.json` | Millbrook Old Town gatehouses, abutting terraces, arcades, Market Square fountain |
| `lonely_road.json` | `pp_abandoned_*` |
| `redrock.json` | Redrock adobe and town props |
| `jungle.json` | Jungle architecture landmarks (`pp_jungle_stilt_house`, ruin set, palapa, canopy tower) |
| `vineyard.json` | Wine-country village houses, campanile church, hillside chapel, winery estate, and square fountain |

`tools/models/pp_fan_<name>.py` and `tools/models/pp_animal_<kind>.py` upsert
`godot/assets/manifests/cast.json`. Other Blender scripts print a JSON row for
a human to paste into the matching family file.

## Credits

CC0 does not require credit. This is the line to paste into the game's
credits and the Steam page.

| Pack | Author | Licence | Source | Used for |
| --- | --- | --- | --- | --- |
| Grass 001 | ambientCG | CC0 1.0 | https://ambientcg.com/a/Grass001 | Meadow grass texture |
| Asphalt 01 | Dario Barresi and Charlotte Baglioni, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/asphalt_01 | Road |
| Penguin Pass stylized road textures (`road_cobble`, `road_brick`, `road_gravel`, `road_dirt`, `road_salt`, `road_asphalt_stamps`) | Penguin Pass | CC0 1.0 | `tools/models/pp_road_*.py` | Course road-surface spans on the road ribbon (cobble, brick, gravel, dirt, compacted salt-flats track with tire ruts, and rare 500 m–1.5 km asphalt wear stamps) |
| Penguin Pass stylized singletrack trail textures (`trail_gravel`, `trail_dirt`) | Penguin Pass | CC0 1.0 | `tools/models/pp_trail_*.py` | Narrow 1.65 m gravel and dirt singletrack trail ribbons (distinct from 9 m road surfaces) |
| Forest Ground 06 | Charlotte Baglioni, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/forest_ground_06 | Forest floor |
| Gravel Ground 01 | Rob Tuytel, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/gravel_ground_01 | Road shoulder |
| Rock Ground 02 | Rob Tuytel, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/rock_ground_02 | Scree |
| Snow 02 | Rob Tuytel, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/snow_02 | Snow |
| Sand 01 | Rob Tuytel, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/sand_01 | Desert sand |
| Kloppenheim 06 (Pure Sky) | Greg Zaal, sky edits by Jarod Guest, via Poly Haven | CC0 1.0 | https://polyhaven.com/a/kloppenheim_06_puresky | Sky |
| Penguin Pass original 3D kit (`godot/assets/penguin-pass/`) | Penguin Pass | CC0 1.0 | `tools/models/*.py` | Every placed mesh: conifers, broadleafs, grass, shrubs, rocks, cliffs, village kit, road props, water, fish, desert saguaros/arch, wheat, hut, viaduct, mount penguin, cosmetic `pp_bike_*` frames and `pp_rider_*` presets — indexed in `godot/assets/manifests/` |
| Penguin Pass cosmetic bikes (`pp_bike_all_rounder`, `pp_bike_aero`, `pp_bike_gravel`, `pp_bike_classic_steel`, `pp_bike_tt`) | Penguin Pass | CC0 1.0 | `tools/models/pp_bikes.py` | Nine-part rigid Blender bike meshes (`.glb`) for the player and bot cosmetic frame selector |
| Penguin Pass cosmetic riders (`pp_rider_nils`, `pp_rider_sigrid`, `pp_rider_henrik`, `pp_rider_maya`, `pp_rider_tomas`, `pp_rider_penguin`, `pp_rider_goblin`, `pp_rider_orc`, `pp_rider_yeti`, `pp_rider_cyber`) | Penguin Pass | CC0 1.0 | `tools/models/pp_riders.py` | Fifteen-part rigid Blender rider presets (`.glb`) for Tier-1 humans and Tier-2 unlock characters |
| Penguin Pass conifers (`pp_pine_1`–`pp_pine_8`) | Penguin Pass | CC0 1.0 | `tools/models/pp_pines.py` | Alpine spruce/pine/larch/fir silhouettes with solid matte scalloped tiers and deep buried root buttresses (`-1.8`..`-2.6 m`, `origin_at_base: false`, `lift_m: 0.0`) sharing `pine_bark.png` and `pine_foliage.png` |
| Penguin Pass broadleaf trees (`pp_broadleaf_1`–`pp_broadleaf_5`) | Penguin Pass | CC0 1.0 | `tools/models/pp_foliage.py` | Roadside broadleaf silhouettes with sculpted leaf cushions and buried buttresses (`-2.0`..`-2.5 m`); `foliage_broadleaf.png`, `foliage_birch_bark.png`, `foliage_autumn.png` |
| Penguin Pass jungle trees (`pp_jungle_1`–`pp_jungle_4`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle.py` | Tropical kapok, coconut palm, strangler fig, and palmetto (`2,332`–`3,516` tris); `jungle_bark.png`, `jungle_foliage.png` |
| Penguin Pass jungle riverbank mangrove (`pp_jungle_dock_1`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_dock.py` | Smooth-shaded stilt-root mangrove for tropical quays (+10.747 m crown, roots buried to −2.6 m); reuses `jungle_bark.png` and `jungle_foliage.png` |
| Penguin Pass distant jungle canopy clumps (`pp_jungle_clump_a`, `pp_jungle_clump_b`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_clumps.py`, `pp_jungle_clump_b.py` | Merged midground tropical canopy groves (`kind: forest_clump`); `jungle_bark.png`, `jungle_foliage.png` |
| Penguin Pass jungle dock pair mate (`pp_jungle_dock_2`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_dock_2.py` | Companion riverbank mangrove for `Theme.water.dock_tree_pair_id`; reuses jungle bark and foliage textures |
| Penguin Pass jungle understory (`pp_jungle_fern_giant`, `pp_jungle_shrub_bloom`, `pp_jungle_log_mossy`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_fern_giant.py`, `pp_jungle_shrub_bloom.py`, `pp_jungle_log_mossy.py` | Giant fern, bloom shrub, and mossy nurse log for jungle scatter (`undergrowth.json`) |
| Penguin Pass mossy karst cliffs (`pp_cliff_moss_b`) | Penguin Pass | CC0 1.0 | `tools/models/pp_cliff_moss_b.py` | Stepped karst shoulder paired with `pp_cliff_moss_a` on jungle slopes; `stone_karst_mossy.png` |
| Penguin Pass jungle horizon (`pp_massif_jungle_spire`, `pp_jungle_hero_peak`) | Penguin Pass | CC0 1.0 | `tools/models/pp_massif_jungle_spire.py`, `pp_jungle_hero_peak.py` | Karst sugarloaf massif and twin-fang hero peak for `jungle.json` horizon fields |
| Penguin Pass jungle landmark kit (`pp_jungle_stilt_house`, `pp_jungle_palapa_pavilion`, `pp_jungle_canopy_tower`, `pp_jungle_ruin_temple`, `pp_jungle_ruin_arch`, `pp_jungle_ruin_pillar`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Stilt village, palapa, lookout tower, and carved ruin set registered in `jungle.json` manifest; composed in `godot/kits/jungle_*.json` |
| Penguin Pass jungle ruin wall (`pp_jungle_ruin_wall`, `pp_jungle_ruin_wall_intact`, `pp_jungle_ruin_wall_mossy`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_ruin_wall.py` | Modular carved jungle ruin wall weighted drop-in pool (~8.1 m span, buried foundation to −1.6 m, `origin_at_base: false`, `lift_m: 0.0`, `allow_flip_180: true`) registered in `jungle.json` manifest; reuses `stone_ruin_carved.png`, `jungle_foliage.png`, `jungle_bark.png`, and `undergrowth_matte.png` |
| Penguin Pass jungle start arch (`pp_start_arch_jungle`) | Penguin Pass | CC0 1.0 | `tools/models/pp_start_arch_jungle.py` | Tropical carved-limestone and bamboo-thatch start/finish arch (7.44 m clear width, 6.00 m clear headroom, 9.27 m peak, buried piers to −2.0 m, `origin_at_base: false`, `lift_m: 0.0`) registered in `jungle.json` manifest; reuses `stone_ruin_carved.png`, `wood_bamboo_timber.png`, `plaster_woven_cane.png`, `roof_palm_thatch.png`, `jungle_foliage.png`, and `undergrowth_matte.png` |
| Penguin Pass jungle ruin sanctuary (`pp_jungle_ruin_sanctuary`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_ruin_sanctuary.py` | Wide Mayan Hall-of-Columns sanctuary (`14.38 × 9.62 m`, `+9.20 m` roof-comb, buried plinth/stairs to −2.0 m, `origin_at_base: false`, `lift_m: 0.0`) registered in `jungle.json` manifest; reuses `stone_ruin_carved.png`, `jungle_foliage.png`, `jungle_bark.png`, and `undergrowth_matte.png` |
| Penguin Pass jungle ruin plaza (`pp_jungle_ruin_plaza`) | Penguin Pass | CC0 1.0 | `tools/models/pp_jungle_ruin_plaza.py` | Ancient Mayan terraced mossy limestone courtyard plaza slab (`9.6 × 6.8 m`, buried battered skirt to −1.2 m, `origin_at_base: false`, `lift_m: 0.0`) registered in `jungle.json` manifest; reuses `stone_ruin_carved.png` and `jungle_foliage.png` |
| Penguin Pass volcanic rocks & props (`pp_cinder_block_a`, `pp_cinder_block_b`, `pp_basalt_column_a`, `pp_basalt_column_b`, `pp_crater_rim_rock`, `pp_fumarole_vent`, `pp_cinder_scrub_a`, `pp_rim_cairn`) | Penguin Pass | CC0 1.0 | `tools/models/pp_volcanic_rocks.py`, `pp_fumarole_vent.py`, `pp_cinder_scrub.py`, `pp_rim_cairn.py` | Volcanic scoria boulders, hexagonal columnar-basalt clusters, crater-rim basalt buttress, sulphur-crusted fumarole chimney, pioneer cinder scrub, and stacked-basalt crater-rim survey cairn with buried skirts (`origin_at_base: false`, `lift_m: 0.0`); reuse `rock_basalt.png`, `deadwood_desert.png`, `undergrowth_matte.png`, `mat_forged_iron.png`, and `mat_desert_wood.png` |
| Penguin Pass horizon stratovolcanoes (`pp_volcano_hero`, `pp_volcano_desert`) | Penguin Pass | CC0 1.0 | `tools/models/pp_volcano_hero.py` | Sculpted horizon stratovolcano massifs (+276 m breached caldera horns, 9 radial lava arêtes, −100 m buried apron skirt, `origin_at_base: false`, `lift_m: 0.0`) with calm horizontal strata and smooth U-encoded carbon-blackened crater soot: `pp_volcano_hero` on `volcanic.json` (`rock_volcano_strata.png`) and `pp_volcano_desert` on `desert.json` (`rock_desert_strata.png`) |
| Penguin Pass triplanar cliff textures (`cliff_granite`, `cliff_sandstone`, `cliff_karst`, `cliff_basalt`) | Penguin Pass | CC0 1.0 | `tools/models/pp_cliff_textures.py` | 1024×1024 seamless stylized rock cliff albedo + OpenGL normal map pairs registered in `ground.json` for triplanar terrain cliff shading across all biomes |
| Penguin Pass Tidewater Coast & Harbour kit (`pp_lighthouse`, `pp_beach_hut_a`, `pp_beach_hut_b`, `pp_seawall`, `pp_coast_quay_deck`, `pp_boat_fishing`, `pp_boat_skiff`, `pp_harbour_warehouse`, `pp_dune_grass_a`–`c`, `pp_marram_clump`, `pp_marram_clump_b`, `pp_coast_pine_a`–`d`, `pp_coast_shade_1`–`3`, `pp_cliff_coast_a`, `pp_cliff_coast_b`, `pp_headland_rock_a`, `pp_headland_rock_b`, `pp_sea_stack_a`, `pp_massif_coast_headland`, `pp_distant_isle`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Coastal headland lighthouse, twin beach-hut colourways, modular 6.4 m seawall, 10 m coastal timber-and-granite boardwalk quay deck, working fishing trawler & open tide skiff, harbour brick warehouse, wind-combed marram dune grass & drift clumps, wind-flagged coastal pine & broadleaf shade tree variants (all aligned leeward `+X`), headland boulders/cliffs/sea stack, and distant sea-horizon headlands & isles with buried skirts/keels (`origin_at_base: false`, `lift_m: 0.0`), registered across `coast.json`, `harbour.json`, `undergrowth.json`, `trees.json`, and `rocks.json` |
| Penguin Pass Fjord Shelf kit (`pp_spruce_1`–`3`, `pp_forest_clump_spruce_a`, `pp_cliff_fjord_a`, `pp_cliff_fjord_b`, `pp_fjord_stack_a`, `pp_fjord_stack_b`, `pp_massif_fjord_wall`, `pp_fjord_hero_wall`, `pp_boathouse`, `pp_turf_house_a`, `pp_turf_house_b`, `pp_turf_bothy`, `pp_ferry_pier`, `pp_ferry_boat`, `pp_harbour_light`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Wind-flagged dark coastal spruces & distant spruce grove (aligned leeward `+X`), wet-slate glacial cliffs & sea stacks, towering far-shore & start-cone fjord hero walls, tar-timber quay boathouse, Nordic turf-roof cottages & crest bothy with buried plinths & descending doorway sub-stairs, heavy timber ferry pier, working coastal fjord ferry, and whitewashed harbour beacon lighthouse (`origin_at_base: false`, `lift_m: 0.0`), registered across `trees.json`, `rocks.json`, and `fjord.json` |
| Penguin Pass Norwegian fjord kit (`pp_fjord_*`) | Penguin Pass | CC0 1.0 | `tools/models/pp_fjord_kit.py` with `pp_fjord_houses.py`, `pp_fjord_harbour.py`, `pp_fjord_nature.py`, `pp_fjord_props.py` | Painted timber houses, barns, turf-roofed cabins, a stave church, a hotel, and a mill; waterfront rorbuer, piers, a ferry, and boats; spruce, birch, pine, undergrowth, wildflowers, and glacial boulders; farm, harbour, and trail props. Registered in `fjord.json`; see [courses/fjord-kit.md](courses/fjord-kit.md) |
| Penguin Pass Vineyard Terraces kit (`pp_vine_row`, `pp_vine_clump_a`, `pp_cypress_1`, `pp_cypress_2`, `pp_vineyard_house_a`, `pp_vineyard_house_b`, `pp_vineyard_church`, `pp_vineyard_chapel`, `pp_vineyard_winery`, `pp_vineyard_fountain`, `pp_massif_vineyard_hills`, `pp_ridge_hero_peak`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Trellised roadside grapevine rows, 5-row midground vineyard clumps, paired Italian cypress verticals, Tuscan wine-village houses, 19.5 m campanile parish church, descent-bend hillside chapel with open bell-cote, wine-cellar cantina with oak barrels & opaque vine pergola, terrace-stone square fountain, rolling Tuscan horizon hills, and sculpted snow-free limestone escarpment horizon hero massif (`pp_ridge_hero_peak`, +292 m crown, -100 m flared piedmont apron, shared by `vineyard` and `gorge` themes over `rock_coast_headland.png`), all with buried plinths/roots/skirts (`origin_at_base: false`, `lift_m: 0.0`), registered across `undergrowth.json`, `trees.json`, `rocks.json`, and `vineyard.json` |
| Penguin Pass Salt Basin kit (`pp_salt_crust`, `pp_playa_cairn`, `pp_salt_works`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Low luminous polygonal salt-pan crust fields (`<= 0.074 m` above ground, `-0.18 m` closed skirt, authoring `stone_salt_crust.png`), stacked sandstone & salt-dusted playa survey cairns (`+1.65 m`, `-0.80 m` buried rubble collar), and weathered timber salt-harvest shed with sliding barn door, loading lip, harvested salt heap, battered sandstone plinth, and closed exterior sub-stairs (`+5.40 m`, `-1.40 m` footing; `origin_at_base: false`, `lift_m: 0.0`), registered across `rocks.json` and `redrock.json` |
| Penguin Pass Harbour Crit kit (`pp_harbour_warehouse`, `pp_harbour_crane`, `pp_fish_market`, `pp_harbour_beacon`, `pp_cargo_bollard`, `pp_harbour_lime_1`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Working port warehouse (`+13.40 m`, `-1.80 m` plinth/sub-stairs), East Mole lattice cargo crane (`+28.50 m`, `-2.00 m` pad), open-bay covered fish market hall (`+9.81 m`, `-1.60 m` plinth/sub-stairs), short utilitarian mole-head navigation beacon (`+9.60 m`, `-1.40 m` footing/sub-stairs), cast-iron mooring bollard (`+1.05 m`, `-0.80 m` footing), and temperate small-leaved harbour street/dock lime tree (`+12.80 m`, `-2.20 m` buried roots; authoring `bark_lime.png`, `foliage_lime.png`), registered across `harbour.json` and `trees.json` |
| Penguin Pass giant redwoods (`pp_redwood_1`–`pp_redwood_8`) | Penguin Pass | CC0 1.0 | `tools/models/pp_redwoods.py` | Coastal giant redwood heroes (`1,971`–`3,488` tris, 29–43 m above ground, buried buttresses to −3.4..−4.0 m); windswept, burl/plateau, candelabra, and dead snag (`pp_redwood_8`); `redwood_bark.png`, `redwood_foliage.png`, `redwood_dead_bark.png` |
| Penguin Pass deadwood (`pp_dead_tree_*`, `pp_dead_bush_*`) | Penguin Pass | CC0 1.0 | `tools/models/pp_deadwood.py` | Standing dead trees and dead woody shrubs (`1,138`–`1,804` tris, buried roots, zero alpha cards); `deadwood_alpine.png`, `deadwood_desert.png`; `alpine.json`, `desert.json`, `farmland.json` |
| Penguin Pass Mount Penguin (`pp_mount_penguin`) | Penguin Pass | CC0 1.0 | `tools/models/pp_mount_penguin.py` | 19,740-triangle granite massif with a snow-covered overhang (+226 m crown, −100 m buried apron, footprint radius 364.5 m); `rock_snowline.png` (512×512) |
| Penguin Pass Pass 2 alpine showcase kit (`pp_alpine_lodge`, `pp_pass_monument`, `pp_gondola_station`, `pp_gondola_pylon`, `pp_snow_fence`, `pp_alpine_chapel`, `pp_road_junction_sign`, `pp_road_barrier_gate`, `pp_ski_rack_bench`, `pp_hay_barn`, `pp_snow_pole_marker`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Pass 2 alpine resort, pass summit, gondola, meadow, and road-junction glTFs (448–5,788 tris): shared `mat_alpine_*.png`, `mat_forged_iron.png`, `road_props_paint.png`, and related textures listed in `SOURCE.md`; buried skirts (`origin_at_base: false`, `lift_m: 0.0`) |
| Penguin Pass biome roadside signboards (`pp_sign_wood`, `pp_sign_bamboo`, `pp_sign_rock`, `pp_sign_coast`, `pp_sign_wayfinder`) | Penguin Pass | CC0 1.0 | `tools/models/pp_sign_*.py` | Blank wood, bamboo, stone stele, coastal pier, and arrow wayfinder signboard glTFs for runtime `Label3D` course copy; buried footings to −0.90 m (`origin_at_base: false`, `lift_m: 0.0`); design contract in [`docs/signs.md`](signs.md), manifest in `road.json` |
| Penguin Pass distant forest clumps (`pp_forest_clump_pine_a`, `pp_forest_clump_pine_b`, `pp_forest_clump_broadleaf_a`) | Penguin Pass | CC0 1.0 | `tools/models/pp_forest_clumps.py` | Ultra-light merged stylized midground canopy clusters (148–168 tris, −4.5..−5.5 m buried hillside skirts) reusing `undergrowth_matte.png` + `COLOR_0` |
| Penguin Pass alpine mountain massifs (`pp_massif_horn`, `pp_massif_ridge`, `pp_massif_wall`, `pp_massif_cirque`) | Penguin Pass | CC0 1.0 | `tools/models/pp_massifs.py` | Smooth-shaded granite massifs (4,836 triangles each, +416..+456 m summits, −80 m buried skirts) sharing `rock_snowline.png` with Mount Penguin |
| Penguin Pass jungle horizon massif (`pp_massif_jungle_ridge`) | Penguin Pass | CC0 1.0 | `tools/models/pp_massif_jungle.py` | Distant tropical cordillera skyline (+345 m crest, −80 m buried skirt); reuses `jungle_foliage.png` on one `Jungle_Ridge` surface |
| Penguin Pass rocks (`pp_rock_*`, `pp_cliff_*`) | Penguin Pass | CC0 1.0 | `tools/models/pp_rocks.py` | Rock archetypes across stone types plus cliff buttresses; buried bedrock skirts (`origin_at_base: false`, `lift_m: 0.0`). Jungle slope rib `pp_cliff_moss_a` (`tools/models/pp_cliff_moss.py`) adds material texture `rock_mossline.png` |
| Penguin Pass desert flora (`pp_saguaro_1`, `pp_saguaro_2`, `pp_desert_arch`) | Penguin Pass | CC0 1.0 | `tools/models/pp_desert_flora.py` | Desert cactus scatter and sandstone arch landmarks |
| Penguin Pass Lonely Road abandoned kit (`pp_abandoned_barn`, `pp_abandoned_house`, `pp_abandoned_wooden_house`, `pp_abandoned_shed`, `pp_abandoned_fence*`, `pp_abandoned_wall*`, `pp_abandoned_well`) | Penguin Pass | CC0 1.0 | `tools/models/pp_abandoned_*.py` | Weathered homestead meshes and weighted drop-in modular fence/wall pools (`_intact`, `_sagging`, `_weathered`, 450–7,008 tris, buried skirts, `allow_flip_180: true`) plus a wishing well composed in `godot/kits/abandoned_*.json` |
| Penguin Pass Millbrook Crossing kit (`pp_bridge_covered`, `pp_bridge_truss`, `pp_shop_bakery`, `pp_shop_bike`, `pp_town_hall`, `pp_watermill`, `pp_quay_wall`, `pp_dock_boat`, `pp_street_lamp`, `pp_market_stall`, `pp_bench_planter`, `pp_bunting_span`, `pp_willow_1`, `pp_willow_2`, `pp_reeds`, `pp_sidewalk_slab`, `pp_plaza_slab`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Riverside-town glTFs for Millbrook Crossing (728–6,408 tris): ridable bridges, buildings, props (including modular sidewalk and plaza slabs), willows, reed clumps; procedural 512×512 textures in `godot/assets/penguin-pass/textures/` (`sidewalk_granite.png`, `sidewalk_flagstone.png`, `sidewalk_cobble.png`, `plaza_granite.png`, `plaza_flagstone.png`, plus per-id textures listed in `SOURCE.md`) |
| Penguin Pass Millbrook Old Town kit (`pp_oldtown_gate`, `pp_oldtown_terrace_a`, `pp_oldtown_terrace_b`, `pp_oldtown_arcade`, `pp_oldtown_fountain`) | Penguin Pass | CC0 1.0 | `tools/models/pp_oldtown_<id>.py` per mesh | Walled market-town glTFs (3,128–6,312 tris): road-spanning gatehouses, abutting half-timber and stucco terraces, ground-floor stone arcades, and Market Square fountain; reuses shared `mat_alpine_*.png`, `mat_forged_iron.png`, and `town_hall_copper.png` with buried footings (`origin_at_base: false`, `lift_m: 0.0`); raised-street paving textures `paving_flagstone` / `paving_granite` in `ground.json` |
| Penguin Pass Redrock Caldera kit (`pp_adobe_house_1`, `pp_adobe_house_2`, `pp_adobe_cantina`, `pp_mission_belltower`, `pp_palm_oasis_1`, `pp_palm_oasis_2`, `pp_sandstone_arch`, `pp_desert_watertower`, `pp_windmill_pump`, `pp_lookout_tower`) | Penguin Pass | CC0 1.0 | `tools/models/<id>.py` per mesh | Desert-town and badlands glTFs for Redrock Caldera (2,282–5,672 tris): adobe buildings, oasis palms, road-spanning sandstone arch prop, water tower, windmill pump, and El Mirador lookout; shared material-named textures (`mat_desert_*.png`, `mat_palm_*.png`, and per-id textures listed in `SOURCE.md`), buried skirts (`origin_at_base: false`, `lift_m: 0.0`) |
| Penguin Pass wooden fences (`pp_fence`, `pp_fence_plain`, `pp_fence_rustic`, `pp_fence_post`) | Penguin Pass | CC0 1.0 | `tools/models/pp_fence.py` | Modular alpine post-and-rail pasture fence weighted drop-in pool with one shared post per joint (`allow_flip_180: false`) and corner posts |
| Penguin Pass pasture animals (`pp_cow_holstein`, `pp_cow_brown`, `pp_sheep`, `pp_pig`) | Penguin Pass | CC0 1.0 | `tools/models/pp_animal_<kind>.py` | Skinned quadrupeds posed live by the herd (hooves at `Y = 0`) for alpine meadows/herds and farmland pastures/barnyards |
| Penguin Pass roadside fans (`pp_fan_*`) | Penguin Pass | CC0 1.0 | `tools/models/pp_fan_<name>.py` | Skinned spectators (one mesh, one armature, `Idle` / `Wave` / `Cheer` clips, soles at `Y = 0`) grouped into Cold/Alpine, Temperate, and Hot/Desert climate wardrobes for start/finish crowds, segment finish arches, villages, and roadside cheer pockets |
| Penguin Pass shrubs (`pp_bush_forest`, `pp_bush_desert`) | Penguin Pass | CC0 1.0 | `tools/models/pp_bush.py` | One sage mesh. Forest is a darker green, desert is pale gray-green |
| Penguin Pass wheat (`pp_wheat`) | Penguin Pass | CC0 1.0 | `tools/models/pp_wheat.py` | Six gold stalks and one ear each, for a field of copies |
| Penguin Pass bridge (`pp_bridge`) | Penguin Pass | CC0 1.0 | `tools/models/pp_bridge.py` | Ridable alpine stone-arch bridge (radial voussoirs, entrance piers, flush timber deck & wheel-guard curbs). Penguin Pass at 80 m for 11.6 m |
| Penguin Pass half-span bridge (`pp_bridge_half`) | Penguin Pass | CC0 1.0 | `tools/models/pp_bridge_half.py` | Half-span ridable alpine stone-arch closer (5.8 m span, 6.4 m clear roadway, flush 2.15 m deck). Overlap a neighbour by about 0.6 m; reuses `bridge_stone.png` and `bridge_plank.png` |
| Penguin Pass avalanche gallery & rock tunnel (`pp_avalanche_gallery_bay`, `pp_rock_tunnel_bay`, `pp_rock_tunnel_portal`) | Penguin Pass | CC0 1.0 | `tools/models/pp_gallery.py` | Modular 8 m alpine avalanche snow-shed bays, 8 m stone barrel-vault tunnel bays with warm amber sconces, and 4 m carved stone portals (`−3.0 m` buried skirts), reusing `bridge_stone.png`, `bridge_plank.png`, and `rock_granite.png` |
| Penguin Pass water kit (`pp_pond`, `pp_creek`, `pp_waterfall`) | Penguin Pass | CC0 1.0 | `tools/models/pp_water.py` | Snappable alpine tarn, 8 m bridge-clearing creek segment, and 4 m drop cliff waterfall sharing `rock_granite.png`, `water_creek.png`, and `water_fall.png` |
| Penguin Pass hut (`pp_hut`) | Penguin Pass | CC0 1.0 | `tools/models/pp_hut.py` | Alpine refuge hut on Penguin Pass at 170 m, stone walls, gable roof, door and window timber |
| Barlow Semi Condensed 1.408 (Medium, SemiBold, Bold) | Jeremy Tribby and The Barlow Project Authors | SIL OFL 1.1 | https://github.com/jpt/barlow | All interface text and numbers |
| Zen Theme | beardalaxy, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/zen-theme | Title-screen music |
| Cyber March | iamoneabe, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/cyber-march | Ride music |
| Bathing in the sun electronic, Pro Sensory, Rocking the Synth Machine, Forever, Intense Fight, On The Road Again | Pro Sensory, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/bathing-in-the-sun-electronic | Ride music |
| Awake!, Battle Theme A, Battle Theme B, Crystal Cave, Town Theme RPG | cynicmusic, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/awake-megawall-10 | Ride music |
| Bossa Nova, Cyberpunk Moonlight Sonata | Joth, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/bossa-nova | Ride music |
| The Field Of Dreams | pauliuw, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/the-field-of-dreams | Ride music |
| My Very Own Dead Ship, Observing the Star, Galactic Temple | yd, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/background-space-track | Ride music |
| Cave Theme | Brandon75689, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/cave-theme | Ride music |
| Tragic Ambient Main Menu | brandon75689, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/tragic-ambient-main-menu | Ride music |
| Snowfall | Kistol, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/snowfall | Ride music |
| Banana Track | skrjablin, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/banana-track | Ride music |
| Bouncy Tune | Ado, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/bouncy-tune | Ride music |
| Chase! | Wolfgang_, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/chase | Ride music |
| Darkness Road | MintoDog, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/darkness-roadremake | Ride music |
| Flowerbed Fields | Zane Little Music, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/flowerbed-fields-loop | Ride music |
| Honey Bear | TinyWorlds, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/honey-bear | Ride music |
| Outer Space Loop | wipics, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/outer-space-loop | Ride music |
| Second Cruise | congusbongus, via OpenGameArt | CC0 1.0 | https://opengameart.org/content/second-cruise | Ride music |
| Godot Engine logo (`docs/img/logos/godot/`) | Andrea Calabró / Godot Engine | CC BY 4.0 | https://godotengine.org/press/ | README and launch posts. Official files, unmodified. Credit: Godot Engine logo by Andrea Calabró, CC BY 4.0. Does not imply endorsement. |
| Rust logo (`docs/img/logos/rust/`) | The Rust Project Developers | CC BY 4.0 | https://github.com/rust-lang/rust-artwork/tree/main/logo | README and launch posts. Official files, unmodified. Credit: Rust logo by The Rust Project Developers, CC BY 4.0. Does not imply endorsement. |
| Penguin Pass coach voice (`godot/assets/sfx/voice/`) | Google Gemini TTS, prompts by Penguin Pass | Gemini API generated audio; not CC0 | https://ai.google.dev/gemini-api/terms | Male Puck and female Zephyr ride announcer clips. Credit Gemini TTS as the source. Does not imply endorsement. |

Per-track pages, download links, and checksums for the music are in
`godot/assets/music/CREDITS.md`.

Optional ambientCG wording, if a credit is given anyway: "Created using
Grass001 from ambientCG.com, licensed under the Creative Commons CC0 1.0
Universal License."

## Licence obligations

Every file under `godot/assets/`, except the interface font and the coach-voice
clips in `godot/assets/sfx/voice/`, is CC0 1.0 Universal
(https://creativecommons.org/publicdomain/zero/1.0/). They may be copied,
modified, and shipped inside a commercial Steam build. Attribution is not
required. There is no share-alike duty and no non-commercial limit. Each
pack directory still carries a `LICENSE.txt` and a `SOURCE.md`; shipping
those next to the files is good practice, not a CC0 requirement.

The one exception is the interface font in
`godot/assets/fonts/barlow-semi-condensed/`, which is SIL Open Font License
1.1. It may ship inside a commercial build; `OFL.txt` must ship with it, and
the font files may not be sold on their own.

Coach announcer clips in `godot/assets/sfx/voice/` are Gemini TTS generated
audio, not CC0. They may ship inside Penguin Pass, including a paid build.
They may not be sold on their own as a voice pack. `LICENSE.txt` and
`SOURCE.md` in that directory name the model, voices, bake date, and terms
URLs, per [voice.md](voice.md). The shipped game must not call the Gemini API.

The Godot Engine and Rust logos under `docs/img/logos/` are documentation
and launch art, not game assets. They are CC BY 4.0. Keep the official
files unmodified, keep each pack's `LICENSE.txt` and `SOURCE.md`, and do
not use the logos in a way that implies endorsement by Godot or the Rust
Foundation.

## Landmarks

Landmark meshes are manifest `pp_*` props only, listed in
[`godot/kits/<id>.json`](../godot/kits/) (`props` plus optional `ops`).
[`pp-place`](../crates/pp-place) parses kits; Godot
[`world/landmarks/`](../crates/pp-godot/src/world/landmarks) loads JSON,
spawns props, and executes `ops` (`kit_ops.rs`). `spawn_one` is kit-only.
Lonely Road pinned `abandoned_*` sites use the seven-mesh abandoned kit
(buildings, fence, wall, well) with deadwood accents via
`godot/kits/abandoned_*.json`. On **Penguin Pass**, Km 0 village (`village`
beside the start straight) and the pass saddle `hut` are
`godot/kits/village.json` and `godot/kits/hut.json`.

## Original models

How a new mesh is built, exported, and checked is in
[blender-assets.md](blender-assets.md).

The `pp_pine_1`–`pp_pine_8` conifers live in `godot/assets/penguin-pass/`
and replace the removed Quaternius pines in `alpine.json`. Flatpak Blender 5.3 runs
`tools/models/pp_pines.py -- --export` to regenerate the glTF exports (7.1–14.4 m
tall, 396–1,156 triangles each, solid matte scalloped tiers, `alpha_cutout: false`,
buried root buttresses), two self-contained 512×512 textures (`pine_bark.png`
and matte `pine_foliage.png`), and preview sheets (`tools/models/previews/pp_pines_lineup.png`,
`pp_pines_detail.png`). `pp_grass_1`/`pp_grass_2`, `pp_broadleaf_1`–`pp_broadleaf_5`
(`pp_foliage.py`, plus `foliage_birch_bark.png` and `foliage_autumn.png`),
`pp_jungle_1`–`pp_jungle_4` (`pp_jungle.py`, `jungle_bark.png`, `jungle_foliage.png`),
`pp_jungle_dock_1` / `pp_jungle_dock_2` (`pp_jungle_dock.py`, `pp_jungle_dock_2.py`),
`pp_jungle_clump_a` / `pp_jungle_clump_b` (`pp_jungle_clumps.py`, `pp_jungle_clump_b.py`,
`kind: forest_clump`), `pp_cliff_moss_a` / `pp_cliff_moss_b` (`pp_cliff_moss.py`,
`pp_cliff_moss_b.py`, `stone_karst_mossy.png`), `pp_massif_jungle_ridge` /
`pp_massif_jungle_spire` and `pp_jungle_hero_peak`, jungle architecture and
understory ids in `godot/assets/manifests/jungle.json` and `undergrowth.json`,
`pp_redwood_1`–`pp_redwood_8` (`pp_redwoods.py`, `redwood_bark.png`, `redwood_foliage.png`, `redwood_dead_bark.png`),
`pp_dead_tree_*` and `pp_dead_bush_*` (`pp_deadwood.py`, `deadwood_alpine.png`,
`deadwood_desert.png`), and the undergrowth kit — `pp_shrub_alpine_a`/`b`,
`pp_shrub_flowering`, `pp_fern`, `pp_flowers_alpine_a`/`b`, `pp_desert_sage`
(`pp_undergrowth.py`) — replace Quaternius grass, bush, and flower scatter ids in
`alpine.json` and desert scrub. Large `pp_cliff_granite_a`/`b` and
`pp_cliff_sandstone_a` outcrops (`pp_rocks.py`) sit on sparse cliff scatter
layers. Course-authored alpine faces also mix `pp_cliff_granite_c`. `pp_viaduct`, `pp_mount_penguin` (smooth-shaded summit and five flanking
ridges, `origin_at_base: false`), `pp_fish`/`pp_fish_gold`, road props
(`pp_milestone`, `pp_delineator`, `pp_segment_arch`, `pp_finish_arch`,
`pp_sign_wood`, `pp_sign_bamboo`, `pp_sign_rock`, `pp_sign_coast`,
`pp_sign_wayfinder`), and the
alpine village kit (`pp_start_arch`, `pp_house_1`/`pp_house_2`, `pp_church`,
`pp_farmhouse`, `pp_winery`, `pp_stone_wall`, `pp_fountain`) are registered in
the matching family files under `godot/assets/manifests/` and documented in
`godot/assets/penguin-pass/SOURCE.md`.

The **Millbrook Crossing** riverside-town kit (`pp_bridge_covered`,
`pp_bridge_truss`, `pp_shop_bakery`, `pp_shop_bike`, `pp_town_hall`,
`pp_watermill`, `pp_quay_wall`, `pp_dock_boat`, `pp_street_lamp`,
`pp_market_stall`, `pp_bench_planter`, `pp_bunting_span`, `pp_willow_1`,
`pp_willow_2`, `pp_reeds`, `pp_sidewalk_slab`, `pp_plaza_slab`; one script per
id under `tools/models/`) supplies ridable bridges, shopfronts, quay furniture,
festival bunting, riverbank willows, reed clumps, and modular granite curb
sidewalk (`pp_sidewalk_slab`, 9.50 m pitch) plus civic plaza paving
(`pp_plaza_slab`, 12 m square) for the `millbrook_crossing` course. Each mesh
exports with self-contained procedural 512×512 textures (`bridge_covered_*.png`,
`shop_bakery_*.png`, `willow_*_*.png`, `sidewalk_granite.png`,
`sidewalk_flagstone.png`, `sidewalk_cobble.png`, `plaza_granite.png`,
`plaza_flagstone.png`, and the rest listed in
`godot/assets/penguin-pass/SOURCE.md`), buried skirts where needed, and manifest
`origin_at_base: false` / `lift_m: 0.0`.

The **Millbrook Old Town** street kit (`old_town_*` under `godot/kits/`, generated by
`tools/old_town_kits.py`) stitches abutting `pp_oldtown_terrace_a` /
`pp_oldtown_terrace_b` townhouses and `pp_oldtown_arcade` *Lauben* shopfronts along the
curve-following Millbrook precinct, bookends West and East thresholds with road-spanning
`pp_oldtown_gate` gatehouses, and centres Market Square on `pp_oldtown_fountain`. Each
mesh is one script under `tools/models/pp_oldtown_*.py`, registered in
`godot/assets/manifests/oldtown.json`, with raised footways using manifest textures
`paving_flagstone` and `paving_granite` (`plaza_flagstone.png`, `plaza_granite.png`).
See [`docs/courses/millbrook-old-town.md`](courses/millbrook-old-town.md).

The ten-mesh **Redrock Caldera** desert and oasis kit (`pp_adobe_house_1`,
`pp_adobe_house_2`, `pp_adobe_cantina`, `pp_mission_belltower`, `pp_palm_oasis_1`,
`pp_palm_oasis_2`, `pp_sandstone_arch`, `pp_desert_watertower`, `pp_windmill_pump`,
`pp_lookout_tower`; one script per id under `tools/models/`) supplies Arroyo adobe
storefronts, mission bell tower, shoreline date palms, the ride-under sandstone
arch, badlands water tower and windmill pump, and the summit lookout tower for
the planned `redrock_caldera` course. Each mesh exports with procedural 512×512
textures (`mat_desert_adobe.png`, `mat_palm_frond.png`, `sandstone_arch_strata.png`,
and the rest listed in `godot/assets/penguin-pass/SOURCE.md`), buried footings or
roots where needed, and manifest `origin_at_base: false` / `lift_m: 0.0`.

The eighteen `pp_rock_*` ids live in `godot/assets/penguin-pass/` and replace
both the removed Quaternius stones and the earlier smooth `pp_boulder_*` meshes
in `alpine.json` and `desert.json`. Flatpak Blender 5.3 runs `tools/models/pp_rocks.py`
to regenerate all 18 glTFs, 3 shared 512×512 seamless textures (`rock_granite.png`,
`rock_sandstone.png`, `rock_basalt.png`, completely self-contained with no
third-party PNG dependency), and the contact sheets (`tools/models/previews/pp_rocks_shapes.png`,
`pp_rocks_matrix.png`). Six fracture-plane archetypes (`block_a`, `block_b`,
`crag`, `slab`, `cluster`, `cobble`, 164–308 triangles each) are paired with
granite, sandstone, and basalt reskins, flat-shaded with a light ridge bevel
and biome-aware base AO in `COLOR_0`. Alpine and desert scatter them in three
size tiers (large outcrops, medium boulders/clusters, and roadside cobbles)
with deterministic per-axis scale jitter and slope-based grounding sink. `pp_bush_forest` and
`pp_bush_desert` are one sage mesh from `tools/models/pp_bush.py`, about
1.55 m tall. Trunks fork and thin until the twig ends inside three to five
larger leaves, so the crown balances the wood. Forest leaves are a darker
green. Desert leaves are the pale gray-green of the wild shrubs. Neither
is scattered. `pp_wheat` is a ripe clump from `tools/models/pp_wheat.py`,
about 1 m tall and 0.6 m across, 264 triangles, six gold stalks to a clump.
Farmland places copies in patches beside the road, about 90 m of wheat
and then open ground, scaled up so the heads read as a field. All Quaternius
rocks, pebbles, and conifers are removed. `pp_bridge` is a short stone arch with a plank deck, from
`tools/models/pp_bridge.py`. Penguin Pass places it at the 80 m crossing for
11.6 m. `pp_bridge_half` (`tools/models/pp_bridge_half.py`) is the matching
5.8 m half-span closer: same 6.4 m clear roadway and 2.15 m flush timber deck,
with both ends kept flush so leftover crossing length can overlap a neighbour
by about 0.6 m without a daylight slit. `pp_hut` is an alpine stone refuge from `tools/models/pp_hut.py` (about
1,222 triangles, 5.24 m × 4.11 m footprint, 4.73 m tall): stepped plinth and
doorstep, stone walls and gables reusing `bridge_stone.png`, open overhanging
shingle gable roof (`hut_roof.png`) with exposed timber purlins and bargeboards,
recessed oak door and shuttered 2×2 windows (`hut_door.png`, `hut_window.png`),
and a corbelled stone chimney. Penguin Pass places it beside the highest crest
of the course (~15 m off the road) with the door (glTF `-Z`) facing the asphalt.
`pp_pond`, `pp_creek`, `pp_waterfall`, and `pp_creek_tunnel`
(`tools/models/pp_water.py`) form a snappable alpine water kit sharing an exact
creek cross-section sized to pass cleanly beneath `pp_bridge`'s arch: `pp_pond`
has one symmetric port (yaw 0° to start a creek, 180° to end it), `pp_creek`
spans 8 m straight, `pp_waterfall` drops exactly 4 m between an upper creek
inlet and lower creek outlet, and `pp_creek_tunnel` sends a creek under a
dressed-stone culvert arch (`bridge_stone.png`) into a dark barrel vault under
a granite embankment so the water can vanish into a roadside bank without
flattening a meadow basin. Penguin Pass places `pp_creek_tunnel → pp_creek → pp_creek_tunnel` at the 80 m
bridge crossing so the stream emerges from an uphill stone culvert, runs under
the bridge, and vanishes into a matching culvert on the meadow side.
Skinned pasture animals (`pp_cow_holstein`, `pp_cow_brown`, `pp_sheep`,
`pp_pig`, one `tools/models/pp_animal_<kind>.py` per kind) export one mesh on
one armature (hooves at `Y = 0`, facing `-Z`) loaded via
`Catalog::skinned_scene` and animated in-game by `pp_world::Herd` and
`PastureHerd`. See [animals.md](animals.md).
Skinned roadside people (`pp_fan_*`, one `tools/models/pp_fan_<name>.py` each)
export one mesh on one armature with `Idle`, `Wave`, and `Cheer` clips (soles at
`Y = 0`, facing `-Z`), loaded via `Catalog::skinned_scene` and animated in-game
by `pp_world::Crowd` and `CrowdGroup`.
Cosmetic bike meshes (`pp_bike_all_rounder`, `pp_bike_aero`, `pp_bike_gravel`,
`pp_bike_classic_steel`, `pp_bike_tt` from `tools/models/pp_bikes.py`) and
rider presets (`pp_rider_*` from `tools/models/pp_riders.py`) export as nine-
and fifteen-part rigid `.glb` files under `godot/assets/penguin-pass/models/`.
They pair with the ride pose solver in `crates/pp-rider` and are indexed in
`godot/assets/manifests/cast.json` with `kind: bike` and `kind: rider`.
Three ultra-light distant forest clumps (`pp_forest_clump_pine_a`,
`pp_forest_clump_pine_b`, `pp_forest_clump_broadleaf_a` from
`tools/models/pp_forest_clumps.py`, 148–168 tris, −4.5..−5.5 m buried skirts,
`kind: forest_clump`) use flat shading and `undergrowth_matte.png`. The four
alpine massifs (`kind: landmark`) use smooth shading and the same granite and
snow as Mount Penguin. `pp_jungle_clump_a` mirrors the pine/broadleaf distant
clumps for tropical courses; `pp_massif_jungle_ridge` is the jungle skyline
counterpart with `jungle_foliage.png`. Previews: `tools/models/previews/pp_forest_clumps.png`,
`tools/models/previews/pp_massifs.png`, `tools/models/previews/pp_jungle_clumps.png`,
`tools/models/previews/pp_massif_jungle_ridge.png`, `tools/models/previews/pp_cliff_moss_a.png`,
and `tools/models/previews/pp_jungle_dock_1.png`.

## What is in the library

50,000,166 bytes (about 48 MiB) under `godot/assets/`. The budget was 80 MB.

| Kind | Count |
| --- | --- |
| Conifer | 5 |
| Broadleaf | 3 |
| Dead tree | 2 |
| Bush (flowering bush, leafy plant, fern) | 3 |
| Grass clump | 4 |
| Flower | 4 |
| Rock | 8 |
| Ground texture | 5 |
| Road texture | 7 |
| Sky | 1 |

Largest files: `Bark_DeadTree_Normal.png` 5.7 MB, the sky HDR 4.4 MB,
`Bark_NormalTree_Normal.png` 4.4 MB, `Bark_DeadTree.png` 4.2 MB,
`Bark_NormalTree.png` 3.9 MB. Bark maps are 2048². Ground maps are 1024².

The models are one family, and they read as a bright alpine morning: green
pines, leafy valley trees, grey snags, painted grey rocks, and small green
plants. The ground textures are photographs, quieter than the trees. Meadow
is a real lawn, scree and forest floor show real grit at 1K, and snow and
asphalt are the calmest. Tile them at the `tile_m` in the manifest and let
the terrain vertex colors tint the meadow so it stays in the same green
family. They are not a painted ground, and they are not 4K scan grit.

There is no snow-dusted pine in the free edition. Use the smaller pines and
the dead trees up high. There is no cliff mesh in the free edition; the
large cliffs in the pack trailer are in the pro/source download. There is
no guard rail, sign, fence, or start arch in this set. A mismatched prop
pack was not forced in.

Triangle counts are above the rough scatter guide for most trees (about
1,600 to 5,700; the guide was 1,500) and for the grass clumps (155 to 622
modeled blades; the guide was 50). `pine_5` is the lightest conifer at
1,646 triangles. Alpha-cutout foliage costs more than the raw triangle
count. Repeat `pine_5` and the shorter grass, and do not carpet thousands
of the heavy trees or the wispy grass.

Pivots are at the origin and the glTF nodes have no transform, so 1 unit is
1 metre and Y is up. Many meshes extend below y = 0. `origin_at_base` is
false for those, and `lift_m` is how far to raise the instance so the
lowest vertex sits on the ground (about 0.24 m for the pines, 0.34 m for
the dead trees, up to 0.32 m for a boulder).

`Bush_Common` was loaded, rendered, and then removed. Its only leaf card
averages red (about 166, 22, 22). The rest of the set is green.

## How to load them

`Catalog` prefers a real Godot import when the sidecar is ready, and
falls back to runtime `GLTFDocument` / `Image.load` when it is not.
3D/world maps prefer `importer="streamed_texture_2d"`; UI/2D prefers
`importer="texture"`.
Imported scatter and landmark meshes keep Godot mesh LODs after Catalog
extract. `tune_prop_materials` does not drop those LOD surfaces. Runtime
`GLTFDocument` does not generate LODs, so that fallback builds them with
`ImporterMesh.generate_lods` on the main-thread load path, using the
4.8 importer default merge angle. [`tools/import-assets.sh`](../tools/import-assets.sh)
pins `meshes/generate_lods=true` on scene sidecars. The ride keeps
Godot's default mesh LOD threshold.

On a scratch project with no GDExtension, both Godot binaries finished
`godot --headless --import` cleanly, including the "Loading docks" step
that aborts on the main project:

| Run | Result |
| --- | --- |
| Official 4.7.2 binary, scratch project | Exit 0. First import 6.5 s, reimport 4.6 s. 61 `.import` files. `.godot/` was 53 MB. |
| Flatpak `org.godotengine.Godot` 4.7.2, same scratch project | Exit 0 in 5.6 s. Passed "Loading docks". |
| Main project (has the GDExtension) | Not re-run here. A flatpak `--headless --import` on that project has already aborted with exit 134 while loading editor docks. |

After that import, `load()` of the 30 glTF files as `PackedScene` took
696 ms. One of those files was the red bush removed afterwards; it is a
90 KB glTF and does not change the result. Reimporting with the `.import`
files kept produced the same UIDs and the same `res://` paths. Deleting
the `.import` files and importing again on this machine produced the same
61 UIDs. The imported `.scn` sizes still drifted by a byte or two, so
`.godot/imported/` is not a stable blob to commit. `.import` files contain
only `res://` paths.

The default texture import is wrong for this set: normal maps came in with
`compress/normal_map=0` and mipmaps off. Scene import has
`meshes/generate_lods=true`, so the imported mesh is not the author's
triangle list. Fixing that means hand-written `.import` files. The runtime
path does not need them.

Runtime loading was timed on the full set:

| Run | Models | Textures and sky |
| --- | --- | --- |
| Official binary, mobile renderer, a real window | 1.95 s | 0.23 s |
| Official binary, `--headless` (dummy renderer, one extra bush) | 1.90 s | 0.22 s |

`res://` opened the raw files with no `.import` beside them. Headless
parsed every file and did not draw. The windowed run is the one that
produced the sheets below: alpha-cutout foliage, bark, rocks, the six
ground quads, and the sky all showed up. Nothing was pink or black.
Nothing had inside-out lighting.

An exported game was not produced. Export templates are not installed, and
a trial `--export-pack` stopped because the scratch project has no
`export_presets.cfg`. The rule to follow, not a result from an export this
session: Godot leaves non-imported files out of the PCK unless the export
preset's include filter names them (`*.gltf,*.bin,*.png,*.jpg,*.hdr` under
`assets/`). Once those bytes are in the PCK, `res://` reads them with
`FileAccess`, `Image.load`, and `GLTFDocument`. Until an export is actually
run, treat that as the documented rule.

```gdscript
# Reference for the Rust side. Call the same Godot classes.
func load_model(path: String) -> Mesh:
    var doc := GLTFDocument.new()
    var state := GLTFState.new()
    var err := doc.append_from_file(path, state)
    if err != OK:
        push_error("gltf %s %s" % [path, err])
        return null
    var packed := doc.generate_scene(state)
    var mesh_instance := packed.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
    return mesh_instance.mesh

func scatter(mesh: Mesh, count: int) -> MultiMeshInstance3D:
    # Every kept model is one MeshInstance and one Mesh.
    # A pine is two surfaces (bark, then leaves). A flower is two
    # (leaves, then petals). Dead trees, grass, and rocks are one.
    # MultiMesh draws every surface, so one MultiMesh per model is enough.
    # Do not build a new material: the surface materials already have
    # alpha scissor at 0.2 and cull disabled. Vertex colors are on the
    # mesh and vertex_color_use_as_albedo is false; leave that off.
    var multi := MultiMesh.new()
    multi.transform_format = MultiMesh.TRANSFORM_3D
    multi.mesh = mesh
    multi.instance_count = count
    var node := MultiMeshInstance3D.new()
    node.multimesh = multi
    return node

func load_texture(path: String) -> ImageTexture:
    var image := Image.new()
    var err := image.load(path)
    if err != OK:
        push_error("image %s %s" % [path, err])
        return null
    image.generate_mipmaps()
    return ImageTexture.create_from_image(image)

func ground_material(albedo: String, normal: String, roughness: String, tile_m: float) -> StandardMaterial3D:
    var mat := StandardMaterial3D.new()
    mat.albedo_texture = load_texture(albedo)
    mat.normal_enabled = true
    mat.normal_texture = load_texture(normal) # OpenGL normal, nor_gl / NormalGL
    mat.roughness_texture = load_texture(roughness)
    mat.roughness_texture_channel = BaseMaterial3D.TEXTURE_CHANNEL_RED
    # Quad is 1 m. Scale UV so one repeat is tile_m.
    mat.uv1_scale = Vector3(1.0 / tile_m, 1.0 / tile_m, 1.0)
    return mat
```

Raise each instance by that asset's `lift_m` before it meets the heightfield.

The sky is an equirectangular HDR. `Image.load` on the `.hdr` succeeded
(2048×1024), and `PanoramaSkyMaterial.panorama` showed it behind `pine_5`.

## Previews

Rendered off a `SubViewport` with the mobile renderer, a daylight sun, a
neutral ground plane, and a 1.8 m post. Labels are the manifest ids.
(Conifer and rock previews now live under `tools/models/previews/pp_pines_*.png`
and `tools/models/previews/pp_rocks_*.png`.)

![Broadleaf and dead trees](img/assets/broadleaf-dead.png)

![Bushes, plant, and fern](img/assets/bushes.png)

![Grass and flowers](img/assets/grass-flowers.png)

Left to right after the post: `grass_common_short`, `grass_common_tall`,
`grass_wispy_short`, `grass_wispy_tall`, `flower_3_single`,
`flower_3_group`, `flower_4_single`, `clover_1`. A few of those labels
overlap.

![Ground and road textures, two repeats across each 6 m quad](img/assets/textures.png)

Top row, far side: snow, gravel shoulder, asphalt. Near side: meadow,
forest floor, scree. Relief from the normal maps is visible on the snow,
the soil, and the scree. Asphalt stays smooth.

![Sky with pine_5 and the 1.8 m post](img/assets/sky.png)

## Rules for adding a pack

Same rules as `godot/assets/README.md`. Short version: CC0, or MIT,
Apache-2.0, or CC-BY 4.0 with the author's credit line copied into the
table above. No NC, ND, SA, GPL, "personal use", or a custom store
licence. One directory per pack, with the pack's own licence file and a
`SOURCE.md` that records the download URL, the date, and the SHA-256.
Keep glTF, not a second copy as FBX or OBJ. Keep textures at 1K or 2K.
Add a row to the matching family file under `godot/assets/manifests/` only after
Godot has loaded the file. Stay near the current size.

## Needs the owner to download

These were not fetched. Each one needs a login, a pay-what-you-want
checkout, or a session cookie.

| What | Why it was skipped | Where to get it | Where to drop it |
| --- | --- | --- | --- |
| Stylized Nature MegaKit, pro and source editions | The free standard edition is already in the library (68 of 116 models). The rest is a pay-what-you-want itch checkout. The author still marks those files CC0. The trailer cliffs are in this edition, not in the free zip. | https://quaternius.itch.io/stylized-nature-megakit and https://quaternius.com/packs/stylizednaturemegakit.html | `godot/assets/third_party/_incoming/stylized-nature-megakit-source.zip` |
| Kenney Nature Kit | CC0 on https://kenney.nl/assets/nature-kit. The download is a "continue without donating" step. The old CDN URL redirects to the page, and `https://kenney.nl/download-link/…` returns 403 without a site session. | https://kenney.nl/assets/nature-kit | `godot/assets/third_party/_incoming/kenney_nature-kit.zip` |
| Forest Vegetation - Sample Pack, Renard Noir | The store page lists MIT and a 16.4 MB download. The file is behind the store (`/download/5545/`), not a public zip. A second author's plants would also break the one-family look. | https://store.godotengine.org/asset/renard-noir/forest-vegetation-sample-pack/ | `godot/assets/third_party/_incoming/forest-vegetation-sample.zip` |
| CC0Tree, Skywolf Game Studios | Named as CC0 on the store. The old asset-library API returned no hit, and `https://store.godotengine.org/asset/skywolf/cc0tree/` was a 404 on 2026-11-20. No public file was found. | The Godot Asset Store page the owner already has | `godot/assets/third_party/_incoming/cc0tree.zip` |

## Rejected

| Candidate | Reason |
| --- | --- |
| Lyricsz "Bike" on OpenGameArt (CC0) | Previewed. It is a chunky red dirt bike, not a road bicycle. OBJ and blend only, 2,521 triangles, separate `frontTire` and `backTire`, no cranks. The OBJ bounds are about 3.4 × 2.4 × 1.6, too big for a bicycle. Not loaded into Godot. |
| Clint Bellanger bicycle on OpenGameArt (CC-BY 3.0) | A rigged upright bike with a pedaling animation, about 820 triangles. Blend only, so Godot cannot import it here (no Blender). It is a BMX, not a road bike. |
| Gaitkit bicycle | The page allows commercial use and then adds its own rules ("do not resell it as an asset"). That is a custom licence, not CC0, MIT, Apache-2.0, or CC-BY. The download was not taken. |
| tevy.dev road bicycle and cyclist | The pages say CC0 and list a 57,900-triangle road bike and a rigged cyclist. There is no named author and no licence file beyond the badge. Left out as unclear provenance. |
| zeroenergygames.com "Ride: Bike & Rider" | The URL returned 404 on 2026-11-20. |
| Quaternius twisted trees, the two heaviest broadleaf trees, three of the dead trees, the large rock-path pieces, mushrooms, petals | In the standard zip, and CC0, but 9,000–10,000 triangles for the twisted trees plus a second bark set, or duplicates of a kept model. Not copied in. |
| `Bush_Common` | Loaded and rendered. Removed. The leaf card is red and the rest of the set is green. |
| Poly Haven `leafy_grass`, `forest_floor`, cracked asphalt | Looked at the thumbnails. Too much leaf litter, autumn leaves, or cracked grit next to these trees. |
| Godot Asset Store copy of the MegaKit | Same CC0 standard edition as the OpenGameArt zip that was actually downloaded. The store file itself was not fetched. |

## Rider and bicycle

Nothing suitable is in the library. No CC0 or CC-BY road cyclist, and no
road bicycle with separate wheels and cranks, could be downloaded without
a login and then loaded in Godot. The two OpenGameArt bikes above are the
closest licence-clear files, and neither is a road bike. The game should
keep building the rider in code.

## Desert survey

No desert files were added. This is only a list.

The same Quaternius pack is the first place to look. The standard zip
contains `Rocks_Desert_Diffuse.png` and no model that uses it, so the
desert rocks are in the pro/source edition (CC0, pay-what-you-want, listed
above). Cacti were not in the file list of the free zip. Whether the paid
edition has them was not checked, because that zip was not downloaded.

Other CC0 sources with direct downloads, not fetched:

- Poly Haven textures: `sand_01`, `sand_02`, `sand_03`, `gravelly_sand`, and the `rocky_terrain` set. https://polyhaven.com/ CC0. Same 1K JPG API as the alpine textures.
- ambientCG sand and rock materials, same licence and zip pattern as Grass001. https://ambientcg.com/
- Kenney Nature Kit, if the owner downloads it. The public page describes trees, rocks, plants, and camping props. Cacti were not confirmed, because the zip never arrived.
- Quaternius "Low Poly Nature Pack" on OpenGameArt, CC0, FBX/OBJ/blend only, no glTF: https://opengameart.org/content/low-poly-nature-pack-1. Not downloaded, so desert coverage is not confirmed.

## Requested ignore rules

Opening the main project in the editor, or running
[`tools/import-assets.sh`](../tools/import-assets.sh), writes `.import`
sidecars and `.godot/` next to this raw set. Please add:

```text
godot/.godot/
godot/assets/**/*.import
```

Do not commit either. `.import` files stay untracked; generate them in
the project that loads them.

## I1 import sidecars

Importer slice **I1** wrote real scene and texture sidecars in the live
`godot/` project. `pp_pine_1` and `pp_hut` import as `importer="scene"`.
The `ground_forest` map and the boot-splash UI image import as
`importer="texture"` / `CompressedTexture2D`. The UI image stays regular
Texture2D, not Texture2D Streamed. Those `.import` files stay untracked.
I4 later made export convert the stage copy
([importer-migration.md](importer-migration.md)).

## I2 loader prefers import

Importer slice **I2** makes `Catalog` prefer a real import when the
sidecar is ready. A mesh with `importer="scene"` loads as `PackedScene`.
A map with `importer="texture"` or `importer="streamed_texture_2d"`
loads as the imported texture. Decode
may use `ResourceLoader.load_threaded_request`. Instantiating the
`PackedScene` stays on the main thread, inside the existing cold-mesh
upload budget. `tune_prop_materials` still runs after the mesh is taken
from the imported scene, and that extract keeps the imported mesh LOD
surfaces. Named rider parts, and whole skinned fans and animals, still
resolve from that scene.

`scene_import_ready` and the texture equivalent treat `importer="keep"`
as not ready. A missing sidecar, keep-import, or a failed import falls
back to `GLTFDocument` / `Image.load`, then to the procedural
placeholder. `PENGUIN_PASS_G4_SPIKE=1` prints
`PENGUIN_PASS_G4_SPIKE path=… source=imported` or `source=raw`; the
default path no longer needs that flag.

The pinned `godot` crate `api-4-8` still hides typed `load_threaded_*`
unless `experimental-threads` is on, so Catalog keeps the dynamic
`call("load_threaded_request")` path. I4 later made export convert
the stage copy. Mip streaming stays off.

## I3 full library import

Importer slice **I3** imports the live catalog with
[`tools/import-assets.sh`](../tools/import-assets.sh). Scatter meshes,
landmarks, bikes, riders, ground and road maps, the sky HDR, and
glTF-shared textures get real `importer="scene"` or
`importer="texture"` sidecars. Scene sidecars pin
`meshes/generate_lods=true`. UI/2D files (`boot-splash.png`,
`window-icon.png`, `logo-mark.svg`, `icon.svg`) stay regular Texture2D,
not Texture2D Streamed. Those `.import` files stay untracked.

`./x smoke` loads the imported set. A missing sidecar still falls back
to raw `GLTFDocument` / `Image.load`. I4 later made export convert
the stage copy
([importer-migration.md](importer-migration.md)). Mip streaming stays
off.

## I4 export ships imports

Importer slice **I4** stops writing `importer="keep"` as the shipping
export contract. [`tools/export-player.sh`](../tools/export-player.sh)
builds a live-shaped stage copy, strips any copied live `.godot/`
cache and `.import` sidecars, then runs
[`tools/import-assets.sh`](../tools/import-assets.sh) on that stage.
The helper seeds real `scene` / `texture` sidecars in the stage
project and runs official 4.8 `--headless --import` with the
GDExtension loaded. Export fails unless a sample glTF sidecar is
`importer="scene"`, not `keep`.

The PCK contains imported resources. Godot export omits original
imported sources, so export then packs those raw stage files into
the PCK. `include_filter` still ships non-imported `assets/`,
`themes/`, `routes/`, `shaders/`, and `kits/` files. Landmark
layouts load from `res://kits`. A missing import can
fall back to `GLTFDocument` / `Image.load`. `.import` files stay
untracked; generate them in the project that loads them. Do not
commit `godot/.godot/`. Mip streaming stays off.

## I6 streamed 3D maps

Importer slice **I6** imports 3D/world maps as Texture2D Streamed.
[`tools/import-assets.sh`](../tools/import-assets.sh) writes
`importer="streamed_texture_2d"` for ground, road, sky, map, and
glTF-shared images. Godot 4.8 `--import` writes
`type="StreamedTexture2D"` and `.stex` dest files. UI/2D files
(`boot-splash.png`, `window-icon.png`, `logo-mark.svg`, `icon.svg`)
stay regular Texture2D (`importer="texture"`,
`mipmaps/generate=false`). Those `.import` files stay untracked.

The streamed importer has no `mipmaps/generate`, `compress/mode`, or
`detect_3d/compress_to`. `.stex` always stores mip levels. Streamed
textures always use VRAM formats. UI/2D keeps the I5b pins
(`compress/mode=0`, `detect_3d/compress_to=0`).

`Catalog` treats `importer="texture"` and
`importer="streamed_texture_2d"` as ready texture imports, so 3D/world
maps load as `StreamedTexture2D`. A missing streamed sidecar still
falls back to `Image.load`. `rendering/textures/streaming/enabled`
stays unset. **I7** turns that toggle on only if a GPU ride shows VRAM
pressure. See [importer-migration.md](importer-migration.md).

## G4 importer spike

Godot adoption **G4** imported one tree (`pp_pine_1`) and one landmark
(`pp_hut`) on a scratch project under `target/g4-importer-spike/`.
`.import` files stay untracked. I2 now prefers a ready scene import on
the default Catalog path; `PENGUIN_PASS_G4_SPIKE=1` only prints the load
source. The shipping conversion is [importer-migration.md](importer-migration.md);
handoffs are [importer-migration-agents.md](importer-migration-agents.md).

Scratch import with the official 4.7.2 binary and no GDExtension finished
cleanly. A copy of the game project that also loaded the GDExtension
wrote the same imported scenes, then aborted with exit 134 after
"Loading docks". I4 later made export convert the stage copy
(`tools/export-player.sh`). With keep-import, `ResourceLoader.exists` is
true and `ResourceLoader.load` fails; `GLTFDocument.append_from_file`
still reads the raw glTF.

Headless load timings on this machine, decode plus mesh extract:

| Path | `pp_pine_1` | `pp_hut` |
| --- | --- | --- |
| Live game `GLTFDocument` | about 7 ms | about 16 ms |
| Imported `ResourceLoader.load` | about 0.3 ms | about 0.5 ms |
| `load_threaded_request` return | about 0.005 ms | about 0.005 ms |
| Threaded wait plus get | about 0.6 ms | about 0.8 ms |

Imported AABBs matched the runtime meshes, including the pine buried
roots at Y = −2.2 m. Surface counts and authored roughness matched.
Bark still arrived with `vertex_color_use_as_albedo` false, so
`tune_prop_materials` still has to run. Default scene import keeps
`meshes/generate_lods=true`. Default texture import keeps
`mipmaps/generate=false`. Those defaults can change scatter look and
are a later Grok 5 shot-match, not a reason to switch the library now.

The importer is faster on these two files, and a threaded request
returns immediately so course pick can stay live. Instantiating the
`PackedScene` still belongs on the main thread, inside the existing
`staging_world` upload budget. An in-game spike run with
`PENGUIN_PASS_G4_SPIKE=1` threaded-loaded `pp_pine_1` in about 0.13 ms
after decode. Landmark placers treat a missing `Catalog::prop` as a
lost mesh and do not retry, so a still-decoding import falls back to
`GLTFDocument` for that call. Scratch-project UIDs do not match a later
import of the same files; a shipping importer slice must generate
sidecars in the project that will load them.

The G4 spike did **not** land the importer as the repo contract. I0
later showed Godot 4.8 `--import` of the live GDExtension project exits
0, I1 wrote real sidecars, and I2 prefers those imports on the default
Catalog path. I4 ships imported resources from the stage `--import`.
Typed `load_threaded_*` bindings still need `experimental-threads`, and
shot match is a later slice. A failed import must still fall back to
`GLTFDocument` and then to the procedural placeholder.

## Sound

Shipped ride sfx today are CC0 or public domain, confirmed on each file's own page on 2026-11-21, except the coach-voice clips in `godot/assets/sfx/voice/`, which are Gemini TTS generated audio documented in [voice.md](voice.md).

Everything below was trimmed or retimed, faded a few tens of milliseconds at
the ends so a loop meets itself near zero, and peak-normalised to about 0.4
before Ogg Vorbis at quality 3. The shipped folder is about 1.95 MB.
`godot/assets/sfx/` has no `.import` files; the game loads the ogg at run time.

Kenney's own download on kenney.nl returned 403 (the page asks for a signed
link). The same Interface Sounds pack is on OpenGameArt with a CC0 badge,
and the zip contains Kenney's `License.txt` stating Creative Commons Zero.
Freesound was tried (`/download/` on a sound page) and redirected to the
login form, so nothing was taken from there, including previews.
BigSoundBank's home page says CC0, and its licence page says "Royalty-Free
Sound License (CC0-like)". That is not CC0. Nothing was downloaded.

No CC0 tyre hum, drivetrain whirr, freewheel pawl, or hawk was fetched. The
tyre and drivetrain levels are computed and logged, and they have no recording.
The coasting layer uses the spoke recording below and is not a freehub.

| File | Source | Author | Licence | What changed |
| --- | --- | --- | --- | --- |
| `alpine-birds.ogg` | https://commons.wikimedia.org/wiki/File:Birds_chirping_in_a_garden.ogg | Akum20 | CC0 1.0, stated on the file page | 50 s from the recording, end fades, peak about 0.37. Seam gap 4 sample units. |
| `alpine-breeze.ogg` | https://opengameart.org/content/wind (`Wind.ogg`) | IgnasD, from WolfTech | CC0 1.0, stated on the page | Tiled to 48 s with an 80 ms crossfade. Seam gap 80. |
| `desert-wind.ogg` | same pack, `Wind2.ogg` | IgnasD, from WolfTech | CC0 1.0 | Tiled to 48 s the same way. Seam gap 74. |
| `desert-insects.ogg` | https://opengameart.org/content/cicada-sounds (`082526-cicadasounds2`) and https://opengameart.org/content/crickets-ambient-noise-loopable | syncopika (cicadas, a phone recording); Wolfgang_ (crickets; the page also names 2DPIXX and kimdagamer) | CC0 1.0 on both pages | Cicadas with the cricket loop mixed under them, 40 s. Seam gap 4. |
| `jungle-bird.ogg` | https://opengameart.org/content/ambient-bird-sounds (`birds-isaiah658.ogg`) | isaiah658 | CC0 1.0, stated on the page | Tropical bird loop for optional theme stems. Looped to 50 s with 400 ms end fades, peak about 0.39. |
| `jungle-canopy.ogg` | https://opengameart.org/content/birds-and-wind-ambient-birds-wind-and-synth (`Birds and Wind - Ambient.ogg`) and https://opengameart.org/content/wind (`Wind.ogg`) | Spring Spring (ambient bed); IgnasD, from WolfTech (wind layer) | CC0 1.0 on both pages | Humid canopy air: lowpassed ambient bed (48 s trim) with tiled breeze under it, mono, peak about 0.38, Ogg Vorbis q3. |
| `jungle-wildlife.ogg` | https://opengameart.org/content/ambient-bird-sounds, https://opengameart.org/content/cicada-sounds (`082526-cicadasounds`), and the same `Birds and Wind - Ambient` track as `jungle-canopy.ogg` | isaiah658; syncopika; Spring Spring | CC0 1.0 on each page | Birds, cicadas, and wildlife bed mixed to 40 s with 350 ms end fades, peak limit 0.37, Ogg Vorbis q3. |
| `wind-rush.ogg` | https://opengameart.org/content/short-wind-sound | Nukaze | CC0 1.0, stated on the page | High-passed around 350 Hz and tiled to 24 s. Seam gap 0. |
| `ratchet.ogg` | https://opengameart.org/content/bicycle-sounds (`bicycle_spokes-1`) | AntumDeluge | CC0 1.0. The page says the spokes sound is an object brushed across a wheel | Tiled to 8 s. This is the coasting layer. It is not a freewheel recording. Seam gap 3. |
| `cowbell.ogg` | https://commons.wikimedia.org/wiki/File:Cowbell.ogg | Freddythehat | Public domain, stated on the file page | First 2 s of a cowbell pattern, not a distant herd. |
| `stream.ogg` | https://opengameart.org/content/park-ambiences (`park_ambience_river.wav`) | Thimras | CC0 1.0, stated on the page | 24 s seamless crossfaded mono loop, 25 ms end fades, peak 0.38, Ogg Vorbis q3. Seam gap 0. |
| `breath.ogg` | https://opengameart.org/content/breathing-tired | Phani29 (the page also names 2DPIXX) | CC0 1.0 | Tiled to 14 s. Seam gap 128 sample units, about 0.004 of full scale. |
| `lap-bell.ogg` | https://opengameart.org/content/bicycle-sounds (`rotating_bicycle_bell-1`) | AntumDeluge | CC0 1.0. The page calls it a child's rotating bicycle bell | Kept the whole 1.3 s. |
| `fish.ogg` | Kenney Interface Sounds, `pluck_001.ogg`, https://opengameart.org/content/interface-sounds | Kenney | CC0 1.0, in the zip's License.txt and on the OpenGameArt page | Re-encoded and peak-normalised. Pitch is raised in the game as the combo grows. |
| `fish-gold.ogg` | same pack, `confirmation_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `combo-break.ogg` | `drop_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `powerup-award.ogg` | `switch_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `powerup-on.ogg` | `open_001.ogg` | Kenney | CC0 1.0 | Same treatment. Peak after encode about 0.51. |
| `powerup-off.ogg` | `close_001.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `segment-enter.ogg` | `select_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `segment-finish.ogg` | `confirmation_003.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `record.ogg` | `confirmation_004.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `pr-fanfare.ogg` | https://commons.wikimedia.org/wiki/File:Four_Ruffles_and_Flourishes_-_U.S._Army_Band.ogg | United States Army Band | Public domain in the United States, U.S. federal government work, stated on the file page | First ruffle and flourish only (0.55–3.55 s), 30 ms fade-in / 220 ms fade-out, peak 0.40, downmixed to mono, 3.00 s mono 44.1 kHz Ogg Vorbis q3. |
| `pr-applause.ogg` | https://opengameart.org/content/applause-in-a-large-hall-or-church (`applause-clapping-church-crowd-immersive.wav`) | eXpl0it3r | CC0 1.0, stated on the page | Trim 4.0–8.2 s, 120 Hz high-pass, 40 ms fade-in / 180 ms fade-out, peak 0.40, 4.20 s mono 44.1 kHz Ogg Vorbis q3. |
| `ghost.ogg` | `pluck_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `badge.ogg` | `select_005.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `ride-start.ogg` | `open_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `pause.ogg` | `close_002.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `ride-saved.ogg` | `select_003.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `ui-move.ogg` | `click_001.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `ui-select.ogg` | `confirmation_001.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `ui-back.ogg` | `back_001.ogg` | Kenney | CC0 1.0 | Same treatment. |
| `crowd-cheer.ogg` | `https://freesound.org/people/4Cairnz/sounds/650783/` | `4Cairnz` | CC0 1.0, stated on the Freesound page | Outdoor UCI Road World Championships (Wollongong) roadside cycling crowd cheering & cowbells; 5.80 s mono trim (34.0–39.8 s), 120 Hz high-pass, 40 ms fade-in / 160 ms fade-out, peak 0.396, 44.1 kHz Ogg Vorbis q4. Seam gap 1. |
| `crowd-applause.ogg` | `https://freesound.org/people/simonlgr/sounds/517484/` | `simonlgr` | CC0 1.0, stated on the Freesound page | Outdoor Montreal Marathon roadside spectator applause & cheers; 5.60 s mono trim (18.2–23.8 s), 120 Hz high-pass, 40 ms fade-in / 180 ms fade-out, peak 0.383, 44.1 kHz Ogg Vorbis q4. Seam gap 2. |
| `crowd-ambience.ogg` | `https://freesound.org/people/jusufa/sounds/198942/` | `jusufa` | CC0 1.0, stated on the Freesound page | Outdoor Marathon Germany roadside cheering, clapping & wooden rattle; 12.00 s seamless equal-power crossfaded mono loop from 8.0–21.5 s (120 Hz high-pass, 1.5 s equal-power loop crossfade), peak 0.407, 44.1 kHz Ogg Vorbis q4. Seam gap 65. |

No hawk clip ships; Commons hawk calls were CC-BY-SA. The "Birds and Wind"
ambient bed on OpenGameArt is CC0; the tropical
`jungle-canopy.ogg` and `jungle-wildlife.ogg` loops process that bed (plus
`Wind.ogg`, isaiah658 birds, and syncopika cicadas) as listed above. The
as3sfxr bird-and-cricket zip on OpenGameArt is generated, and was not used.
