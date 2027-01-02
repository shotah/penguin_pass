# Hero shots

Planned README and GitHub Pages marketing frames for Penguin Pass. Distances are metres along the shipped 3D centreline in `godot/routes/<id>/route.json`. When older prose disagrees with the JSON, treat the JSON as authoritative for landmark and segment metres.

## Capture rules

- Chase camera for every hero. First-person only as a spare for a tunnel mouth.
- Stand 40–80 m before the landmark so chase view puts the feature ahead of the rider (same practice as the desert-arch shot at ~1970 m for the arch at 2032 m, and the Penguin Pass gallery shot at ~7890 m for the gallery at 7930 m).
- HUD on. Daylight unless a later atmosphere pass asks otherwise.
- 1280×800 for README; 1920×1080 for site hero and Steam.
- One hero per course for the public gallery, plus supporting frames on loops with more than one defining beat.
- `./x course-shots` is a six-stop QA tour, not the marketing list. Marketing frames use the stands in this doc.
- Capture tooling: `godot/tests/shot.gd` with `--course`, `--distance`, `--camera`. Fake trainer / `--no-bluetooth`. Write review captures under `target/shots/verify/` or a scratch folder deleted when the job ends; checked-in pictures live under `docs/img/shots/`.
- **Status:** captured and promoted to README / GitHub Pages. Public ride heroes and supporting frames live under `docs/img/shots/showcase/` at 1280×800.

## Public split

| Surface | Content |
| --- | --- |
| README Screenshots | One hero per built-in loop, plus ride-together, one workout, the PR celebration, and the atmosphere strip |
| GitHub Pages gallery | Heroes plus supporting frames (Temple Run interior, salt east-tempo windmill, vineyard stair, fjord tunnel, tidewater south strand, PR celebration) |
| Atmosphere | Millbrook Crossing / Redrock Caldera until new biomes have their own dawn, fog, and night frames |

## Welcome to the Jungle (`welcome_to_the_jungle`)

Tropical karst river valley: stilt village launch, twin bridges, Karst Stair waterfall, and cobble Temple Run (segment 9501.0–10294.0 m; cobble from 9491.0 m).

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero (public)** | 9780 | chase | Sanctuary (`jungle_temple_sanctuary` 9802.1 m), ruin crossroads (`jungle_ruin` 9849.2 m) — promoted as `jungle-ride.png` |
| Temple arch (planned) | 9450 | chase | Temple arch (`jungle_arch` 9501.2 m), cobblestones-soft road, carved stone ahead |
| Inside the city | 9620 | chase | Courtyard (`jungle_temple_courtyard` 9587.8 m), temple avenue, flagstone road — promoted as `jungle-temple-run.png` |
| Village open | 80 | chase | Stilt houses (`distance_m` 130.0 m), river sprint, Karst River |
| Twin bridges | 730 | chase | Twin stone-arch decks (crossings 775.9 m and 787.5 m) over Karst River |
| Waterfall stair | 4220 | chase | Waterfall (`jungle_waterfall` 4277.2 m) on Karst Stair |
| Lookout crest | 7320 | chase | Lookout Crest (`distance_m` 7373.6 m) |

## Salt Basin (`salt_basin`)

Desert kidney playa: salt-flat ribbon, east tempo windmills, north-shore salt works, distant temple, and mesa ruin overlook. Salt-flat road 0–12792 m; finish arc 18826–19246 m. A start frame at ~20 m is too early — the arch fills the shot before the pan opens.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 140 | chase | Salt-flat tire-track road, open pan, watertower (180.0 m), mesas |
| East tempo | 4920 | chase | Windmill (5000.0 m), luminous flats, mesa horizon |
| Salt works | 9720 | chase | Salt works (`salt_works` 9800.1 m), north-shore bend, pan visible |
| Temple vista | 11720 | chase | Distant temple (11800.1 m) on the north pan |
| Mesa crest | 14980 | chase | Ruin overlook (15083.7 m), parapet, basin below |
| Aerial | 15050 | helicopter | Kidney playa, mesa shelf, ribbon back toward the arch |

## Vineyard Terraces (`vineyard_terraces`)

Hillside wine loop: village church vista, cypress allée, terrace staircase, chapel descent, and mill-race return. Grape rows are `pp_vine_row` scatter beside the road — marketing shots need vines in the ride with village, stair, or chapel.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Village open | 50 | chase | Church vista (40.0 m), village (90.0 m), bunting |
| **Hero** | 1740 | chase | Cypress allée (1820.3 m), vine rows both sides, rising contour |
| Terrace Stair | 5400 | chase | Balcony winery (5486.0 m), stacked lower ribbon, vine terraces |
| Chapel bend | 11360 | chase | Chapel (11432.4 m) on the descent |
| Mill race | 13020 | chase | Stone-arch deck (crossing 13060.6 m), winery (13136.7 m) beside the water |
| Aerial | 7580 | helicopter | Ridge saddle over vine rows and village floor |

## Fjord Shelf (`fjord_shelf`)

Norwegian fjord loop: Skarvvik ferry quay, shore farms, the cliff road through the Narrows, the Shelf Stair hairpins, and the high shelf home.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Ferry open | 60 | chase | Timber quay, painted houses, ferry berth, far wall |
| Cascade | 2100 | chase | Spray beside the road, stone arch (2126.6 m), steamer on the water |
| **Hero** | 2450 | chase | Cliff on the left, guard stones, fjord water, falls at the head — promoted as `fjord-shelf-ride.png` |
| Tunnel | 2680 | chase | Rock tunnel mouth (gallery 2722.5 m), guardrail, water — promoted as `fjord-tunnel.png` |
| Falls approach | 3600 | chase | Stone arch (3667.9 m), fjord head, snow peaks |
| Viaduct | 8600 | chase | Viaduct (8637.4 m), falls across the fjord |

## Tidewater Headland (`tidewater_headland`)

Coastal lollipop: harbour quay, tidewater strand rollers, lighthouse crest over the sea, and south strand.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Harbour open | 140 | chase | Harbour front, creek bridge (203.0 m), lighthouse on the far headland |
| Beach huts (planned hero) | 1620 | chase | Beach huts (1680.7 m), ocean, dune grass, rollers |
| Headland climb | 4900 | chase | Sea rocks, cliff shelf, lighthouse growing ahead |
| **Hero (public)** | 6100 | chase | Lighthouse (6185.1 m), parapet, sea panorama — promoted as `tidewater-headland-ride.png` |
| South strand | 8520 | chase | South huts (8608.2 m), cliff drop behind |
| Aerial | 6120 | helicopter | Lollipop stem and headland in the ocean |

## Penguin Pass (`penguin_pass`)

Flagship alpine grand tour: resort village, avalanche gallery, Col du Pingouin, cliff chapel, and canyon rock tunnel.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 7890 | chase | Avalanche gallery (7930.0 m) and snow (current README beat) |
| Col | 8400 | chase | Col du Pingouin summit (`pass_summit` 8452.0 m), obelisk ahead |
| Chapel | 4980 | chase | Cliffside chapel (`alpine_chapel` 5039.0 m) |
| Rock tunnel | 11020 | chase | Canyon descent tunnel mouth (gallery 11075.0 m) |

## Millbrook Crossing (`millbrook_crossing`)

Alpine valley Figure-8: Old Town square, watermill towpath, Koppenberg tunnel, and ridge overpass.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 320 | chase | Market Square (from 260.0 m), Town Hall, church, Mount Penguin (keep) |
| Watermill | 500 | chase | Watermill crossing zone, mill outlet, towpath |
| Koppenberg tunnel | 2100 | chase | Forest tunnel approach (from 2053.5 m) into Koppenberg cobbles |
| Figure-8 overpass | 4480 | chase | Over-tunnel overpass (from 4421.4 m), lower lobe road below |

## Redrock Caldera (`redrock_caldera`)

Desert Figure-8: oasis town, sandstone arch, badlands, and El Mirador canyon.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 1970 | chase | Sandstone arch (2032.0 m) framing the horizon (keep) |
| Oasis town | 300 | chase | Oasis palms, arroyo town frontage |
| El Mirador lookout | 5880 | chase | El Mirador climb, lookout tower (5938.6 m) on the canyon rim |

## Lonely Road (`lonely_road`)

Solitary prairie highway: golden wheat scatter and abandoned farmsteads without bots.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 1340 | chase | Wheat flats, abandoned barn (1380.0 m) (keep) |
| Wheatfield Rise | 5450 | chase | Wheatfield Rise zone (climb from 5301.0 m), open ridge |

## Tuning Loop (`tuning_loop`)

Developer flat loop for ERG and pacing checks: hay-bale dash and barn straight.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| **Hero** | 1000 | chase | True-flat Hay Bale Dash, hay barn (1043.4 m) |
| Start straight | 80 | chase | Launch straight, calibration scenery |

## Harbour Crit (`harbour_crit`)

Harbour criterium: Inner Quay cobbles, cargo crane, lock-cut iron deck, Harbour Steps, and church terrace. Recaptured after the harbour kit rebuild; placeholder trees and rocks are gone.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Inner Quay | 80 | chase | Bunting, cobbles, harbour water, crane ahead |
| **Hero (public)** | 250 | chase | Cargo crane, quay lamp, cobbles, harbour water — promoted as `harbour-crit-ride.png` |
| Lock-cut approach | 840 | chase | Iron truss ahead (crossing 900.0 m), harbour basin, crane |
| **Lock-cut (public supporting)** | 920 | chase | Rider on the iron truss deck, crane framed through the span — promoted as `harbour-lock-cut.png` |
| Warehouse terrace | 1300 | chase | Brick road, warehouse, harbour water |
| Harbour Steps | 2120 | chase | Harbour Steps climb (from 1980.1 m), cobble kicker, +7% grade |
| Church crest | 2340 | chase | Town church (2401.1 m), terrace above the quay |
| Town square | 3220 | chase | Town square building, brick road, harbour |
| Outer quay beacon | 6220 | chase | Mole-head beacon, cobbles, harbour water |

## Crater Bore (`crater_bore`)

Volcanic through-cone: ash plain, west bore portal, inner bench observatory, and crater lake.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Observatory (planned hero) | 6420 | chase | Observatory (6483.1 m) and crater lake from the inner bench |
| West Bore portal | 5340 | chase | West Bore mouth (gallery 5401.2 m) |
| Inside West Bore | 5520 | chase | Tunnel gallery, lake rim light |
| **Hero (public)** | 120 | chase | Outer ash slope, cone ahead — promoted as `crater-bore-ride.png` |

## Cinder Corkscrew (`cinder_corkscrew`)

Volcanic corkscrew climb around a cinder cone, rim bore, and stacked coils.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| Lower coil (planned hero) | 2600 | chase | Lower coil, cone mass, ribbon already earned below |
| **Hero (public)** | 3680 | chase | Rim rock tunnel (gallery from 3715.7 m) — promoted as `cinder-corkscrew-ride.png` |
| Crest | 4100 | chase | Rim crest zone (from 4014.3 m), parapet overlook |
| Aerial | 4150 | helicopter | Stacked coils, crater rim |

## Double Crossover (`double_crossover`)

Limestone gorge pretzel: river viaduct, spur crest deck, tunnel under the high road, and valley underpass.

| Role | Stand (m) | Camera | Must be in frame |
| --- | ---: | --- | --- |
| First viaduct (planned hero) | 3700 | chase | First viaduct (crossing 3742.8 m), river, lower road the rider takes later |
| **Hero (public)** | 5840 | chase | Crest balcony (from 5423.2 m), gorge parapet — promoted as `double-crossover-ride.png` |
| Tunnel under crest road | 8020 | chase | Rock tunnel underpass (gallery 8054.2 m) |
| Valley under the viaduct | 10180 | chase | Underpass zone (from 9580.4 m), viaduct silhouette above |

## PR celebration

Feature frame, not a course stand. Capture with `godot/tests/shot.gd --set --pr-celebrate` on the default Penguin Pass ride at 340 m. The public shot is the letters emblem (`pr-letters`), promoted as `pr-celebration.png`.

## Next capture

The 1280×800 set under `docs/img/shots/showcase/` is the public README and GitHub Pages gallery. Supporting frames from the stands above land beside the heroes on Pages.

A later pass can recapture 1920×1080 site heroes and Steam frames from the same stands (`--camera chase` or `--camera helicopter` where listed). That full-HD recapture can wait.

Keep atmosphere on Millbrook / Redrock until per-biome dawn, fog, and night frames exist.