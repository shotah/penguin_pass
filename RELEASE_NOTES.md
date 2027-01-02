<!-- Player-facing bullets for the next numbered release (What's new only). Edit before ./x release. -->

### Trainer, performance, and menus

* retry a Bluetooth connection on Linux with scanning briefly paused when scanning gets in the way, for trainers, heart-rate straps, and Zwift controllers
* fix leaks and repeated work that made the game slow down, freeze, or crash on longer rides, including a road mesh leak on Endless Road
* speed up course loading by skipping a full-course scenery pass and duplicate terrain work
* reduce stutter at the start of a ride and while riding by spreading distant terrain and scenery loading across frames
* make the View distance setting apply to trees, rocks, distant terrain, haze, and how far ahead the world loads, even when changed mid-ride
* lighten the water and cloud effects and the large water surfaces on fjord courses
* cut per-frame work for the HUD, sky, weather, sound, shadows, and distant riders, crowds, and animals
* click the left and right arrows with the mouse to change values in Settings, Rider & bike, and Random closed loop
* preview a random closed loop before building it, with explicit Preview route and Build route rows so stepping terrain and seed no longer freezes the menu

### Fjord Shelf

* rebuild Fjord Shelf as a 17.1 km Norwegian fjord loop with 302 m of climbing, from the Skarvvik ferry quay up the Shelf Stair hairpins to the Eagle Balcony and home over high pastures and down a mill glen
* carve the fjord as one landscape, with sheer rock walls, hanging valleys, waterfalls, glaciers, and water that reflects the cliffs
* fill the shores with new Norwegian houses, red barns, turf-roofed cabins, a stave church, fishing hamlets, ferries, boats, spruce, and birch
* resurface the road with Norwegian markings and line it with guardrails, granite guard stones, stone parapets, roundpole fences, and a timber quay

### Millbrook Crossing

* rebuild the town as a walled old European market town, with a stone gatehouse at each end, narrow townhouses, arcades, alleys, courtyards, and walled gardens
* add a market square with a stone fountain and stalls in front of the town hall, and a walled churchyard beyond it
* line the streets with stone sidewalks, curbs, and matching granite gutters that follow the bends and ramp down smoothly outside the gates
* keep lamps, posts, and buildings out of the road through town
* replace the asphalt before the finish with brick and ease the cobblestones after the start, keeping the same route and gradients and about the same lap time

### Penguin Pass

* flatten the alpine valley floor so the road sits level with the village, the houses and watermill are in view, and the meadows rise through foothills into the mountains
* raise the village creek out of its deep trench so it runs across the valley floor
* expand the start and finish village with more shops, chalets, a town square, and a second row of houses and a church behind the main street
* add log cabins, a new chalet-style village house, and snowmen beside the cabins and at the summit
* add a stone shelter, a lookout tower, and a pasture along the canyon descent
* add granite parapets, chain-linked stone bollards on the hairpins, and timber guardrails, and tilt roadside railings to follow the slope
* hang a gondola cabin from only one ski-lift tower so the lift looks less repetitive
* line up wind-shaped alpine trees with the prevailing wind
* fix grass showing through stone plazas

### Roadside signs

* add roadside welcome, distance, and summit signs to Penguin Pass, with direction arrows that point toward the road

### Music

* match the music to where you are riding, with gentler songs in villages by default
* score each part of Penguin Pass, from the village and meadows through the climbs and quiet summit to the fast descent
* change the music with altitude on alpine and volcanic courses, including generated routes and Endless Road
* sort the bundled songs into narrower moods and fade more smoothly between areas, keeping the current song when it still fits

### Crowds and animals

* replace every roadside spectator with a more natural, expressive person and add a new cheering fan, each with their own idle, wave, and cheer
* stand spectators on top of sidewalks, plazas, and decks so their feet no longer sink in
* rebuild the cows, sheep, and pigs as lifelike animals whose necks and legs bend naturally
* give herds more natural behaviour: they graze and chew, walk with planted hooves, stay near their own kind, watch passing riders, swish their tails, flick their ears, and breathe
* ramp wooden fences smoothly up hills, share a single post at each joint, and move animal pens back from the road so no side of the fence is missing

### For course and model authors

* shape a whole fjord or glacial valley with a `trough` in `route.json`, and let the engine cut the road, bridges, tunnels, and streams into it
* place roadside signs with your own text and automatic distance countdowns in wood, bamboo, stone, coastal, and wayfinder styles
* give any area, climb, sprint, or altitude band its own music mood, a dedicated song, or silence
* build streets that follow the curve of the road, with paving, props, and spectators, and catch anything that crowds the road in `./x course-check`
* use the new guides for building crowd characters and for rebuilding and adding pasture animals
