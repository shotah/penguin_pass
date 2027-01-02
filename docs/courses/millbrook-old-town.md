# Millbrook Crossing — Old Town Remodel Plan

Design plan for remodelling the Millbrook Crossing town precinct (`5599–6001.4 m` / `0–482 m`) into a cohesive, curve-following old European alpine market town. The road centreline stays byte-for-byte unchanged so saved records remain valid; all street layouts use the road-following `street` op (`along`, `out`, `turn_deg`) and zone `"furniture": "paved-street"` with `"enclosure": "village-lane"`.

## 1. Character & Palette

**Character:** An old **Alpine–Burgundian / Tyrolean walled market town** (think Innsbruck Altstadt, Colmar, and Annecy) — two fortified stone gatehouses bookending a continuous curved street wall of tall, narrow abutting half-timbered and pastel-stuccoed burgher townhouses, shaded ground-floor stone arcades (*Lauben*), a framed Market Square with a tiered stone fountain, a walled linden-shaded Church Close, and brief cobble alleys ending against garden walls and trees.

The palette stays strictly within [`art-direction.md`](../art-direction.md) luminance bounds (`0.18..0.88` sRGB) and harmonizes with existing `pp_house_1..3`, `pp_town_hall`, `pp_church`, `pp_shop_bakery`, `pp_shop_bike`, and `pp_start_arch` while cooling down the all-orange roof monotony with weathered blue slate:

| Role | sRGB hex | Use |
| --- | --- | --- |
| Ashlar & gatehouse stone | `#7B848F` – `#959FA8` | Gatehouse masonry, arcade piers, battered plinths, quoins |
| Aged limestone flagstone | `#C6BEB0` – `#B4ACA0` | Raised footways, Market Square terrace, Church Close |
| Gutter & kerb granite | `#6A727C` – `#818994` | Flush carriageway gutter, stepped kerb blocks, alley setts |
| Townhouse plasters | `#EAE0CC`, `#D9B075`, `#C3CCB6`, `#CFA18E` | Warm parchment, sunlit ochre, sage limewash, faded rose clay |
| Roofs | `#3D4B5E` – `#4E5E74` / `#A4543C` | Weathered alpine slate (cool counterbalance) and aged clay tile |
| Timber & iron | `#6F4B2F` / `#283446` | Heavy oak half-timbering, beams, brackets; forged iron (`>= 0.18` sRGB) |
| Shutters & civic accents | `#3E786B`, `#547FA0`, `#E8C268` | Alpine green, slate blue, verdigris copper, clock/lantern brass |

## 2. Baseline Problems & Remodel Fixes

| Baseline issue (from before shots) | Remodel fix |
| --- | --- |
| **Bollard in the road on bends** (`chase_0170m`): rigid straight `pp_sidewalk_slab` chords cut across the `R115`/`R240` bends, dropping an iron bollard inside the riding lane while outer ends swing into grass. | Every street block uses the curve-following `street` op. All props stay strictly `>= 3.0 m` from the centreline (`>= 3.7 m` for lamps, `>= 5.8 m` for facades). |
| **Green turf strip between road and kerb** (`chase_0120m`, `chase_0320m`, `chase_5640m`): the `2.4–3.6 m` road shoulder shows raw green grass between carriageway and sidewalk. | Continuous flush gutter apron (`inner: 2.4, outer: 3.25, lift: 0.0`) seals the shoulder cleanly to the raised footway (`inner: 3.1, lift: 0.12`). |
| **"Domino islands" on empty pasture** (`overview_0240m`, `aerial_0200m`, `aerial_0360m`): isolated rectangular blocks separated by `20–30 m` turf voids, a `~150 m` empty gap across start/finish, and dead-end side alleys on bare grass. | Continuous stitched `old_town_*` kits wrap the seam and span `5602–6001.4 / 0–482 m`. Market Square is enclosed on three sides; side alleys terminate against rear walls, houses, and trees. |
| **Modern highway cues in historic town** (`chase_5640m`, `chase_5800m`, `chase_0320m`, `chase_0470m`): asphalt with white dashed lane lines on `5599–6001 m`; automatic highway reflector posts; fans stranded on grass (`chase_0030m`). | Set all town zones to `"furniture": "paved-street"`; convert `5599–6001 m` to warm `brick-road` and `0–305 m` from `cobblestones-hard` (`1.6`) to gentler identical-looking `cobblestones-soft` (`1.45`); place all fans on raised paving. |
| **Monotonous suburban roofs & abrupt exits** (`chase_0120m`, `chase_0470m`): identical freestanding orange-roofed chalets and a sudden chop to empty lawn before the watermill. | Mix narrow abutting gables, eaves-parallel dormers, ground-floor stone arcades, and blue-slate roofs; anchor both town thresholds with stone gatehouses (`5616 m`, `466 m`) and tapered stone-wall wings. |

## 3. Street Cross-Section

Measured perpendicular from road centreline (`out`, mirrored left and right):

```text
out (m):  0.0         2.4   3.0  3.55  4.3    5.45         9.8      13.8         21.2
          |== Road ==|=Gutt=|Kerb|Lamp |Fans  |Facade=======+========| Meadow / Plaza Back
lift (m):      0.0      0.0  +0.12 (weathered granite terrace 3.0..13.8)
```

| Band / line | `out` (m) | `lift` (m) | Role & clearance notes |
| --- | --- | ---: | --- |
| Carriageway | `0.00 – 2.40` | `0.00` | Flat riding deck; riders use `\|out\| <= 2.05 m`. Always clear and high-contrast. |
| Flush stone gutter | `2.40 – 3.15` | `0.00` | Meets carriageway flush (`0.15 m` tuck under kerb); hides grassy shoulder. Zero props or fans. |
| Kerb edge | `3.00` | `+0.12` | Raised footway step; shaded granite kerb blocks along `inner = 3.0`. |
| Lamp & furniture line | `3.55` | `+0.12` | `pp_street_lamp` (`half_z = 0.33 m` -> inner edge `>= 3.22 m`, clear of `3.2 m` limit). Staggered every `28–32 m` per side. |
| Spectator fan line | `4.20 – 4.70` | `+0.12` | Fans stand on raised stone paving facing the road (`>= 3.8 m`), widening to `4.8–9.2 m` in Market Square. |
| Street-pocket benches | `4.40 – 5.10` | `+0.12` | `pp_bench_planter` (`half_z = 0.55 m` -> inner edge `>= 3.85 m`) in pockets, gardens, and squares. |
| Raised terrace paving | `3.00 – 13.80` | `+0.12` | Runs beneath front-row origins (`out = 9.0–11.0 m`) and tucks cleanly behind rear walls (`outer: 15.0` at Start Plaza, `27.5` in Market Square). |
| Facade line | `5.30 – 5.70` | `+0.12` | Intimate `~10.9 m` European corridor with `±0.15 m` organic stagger (`>= 6.40 m` within `±3.2 m` of bunting spans; `>= 7.25 m` within `±6.5 m` of Start Arch at `18 m`). Every exposed row end at gates, alleys, gardens, and plazas is capped by a windowed-side building (`pp_house_1..3`, `pp_shop_*`) so zero blank party walls face the rider. |
| Pockets & alleys | `13.50 – 28.00` | `0.02` / `0.09` | Cobble pockets behind `Courtyard Pocket` / `Tanners' Nook` (`outer: 20.5`) and `4.6 m`-wide side alleys (`outer: 28.0`) ending against stone walls and trees. |

**Road surfaces (rolling resistance):**
- `5599 – 6001.4 m`: **`brick-road`** (`1.35`) — fast, warm herringbone sprint corridor through West Gate and Finish Straight; replaces modern highway asphalt.
- `0 – 305 m`: **`cobblestones-soft`** (`1.45`) — identical cobble look with fairer rolling resistance than baseline `cobblestones-hard` (`1.6`).
- `305 – 547.5 m`: **`brick-road`** (`1.35`) — warm herringbone deck framing Market Square (`320 m` hero), Church Close, East Gate, and the bridge approach.

## 4. District-by-District Plan (`5599 – 6001.4 / 0 – 482 m`)

All three town zones (`finish-corridor` `5599–6001.4 m`, `old-town-launch` `0–260 m`, `market-square` `260–482 m`) use `"enclosure": "village-lane"` and `"furniture": "paved-street"`.

1. **West Gate & Rivergate Arrival (`5599 – 5662 m`, straight):** Waterfront Sprint arch at `5599 m` hands off to `brick-road`. At **`5616 m`**, **`pp_oldtown_gate` (West Gate)** spans the road, anchored on `5602–5616 m` (both sides) by short curtain-wall wings (`pp_stone_wall`) and lime trees (`pp_harbour_lime_1`) hiding the promenade seam. Inside (`5622–5662 m`), tight abutting terraces establish immediate enclosure, with a `5 m` **West Alley** right at `5658 m` backed by a stone wall and rear gable.
2. **Guild Street & The Return Bend (`5662 – 5886 m`, straight to `~5787 m`, `R240` right to `~5891 m`):** Rhythmic merchant boulevard mixing `pp_oldtown_terrace_a/b`, `pp_oldtown_arcade`, `pp_house_2`, and restrained shop accents (`pp_shop_bakery`, `pp_shop_bike`). On the right (`5745–5765 m`), a shallow **Courtyard Pocket** steps back `3 m` for a lime tree, bench, and cheering spectators. On the `R240` right bend (`5787–5886 m`), the outer (left) curved arcade crescent dominates the chase view (`chase_5800m`), broken by **Merchant Alley** left at `5815 m`. Overhead `bunting` spans at `5720 m` and `5845 m`.
3. **Finish Boulevard & Start Arch Forecourt (`5886 – 6001.4 / 0 – 38 m`, straight):** Eliminates the baseline `150 m` grass void. Continuous terraced rows funnel the sprint (`5886–5960 m`), widening cleanly into a festive **Start/Finish Plazetta** (`5960–38 m`, facade line `7.2 m`) around `pp_start_arch` (`18 m`). Keep `12–24 m` (`out < 6.5 m`) clear of lamps and benches so the arch piers (`out ≈ 4.0–5.2 m`) sit cleanly on raised flagstones; crowd cheering lines pack `5930–5995 m` and `25–38 m`.
4. **Old High Street & Cobble Curve (`38 – 306 m`, straight `38–110`, `R240` right `110–173`, `R115` right `173–233`, `R240` right `233–296`):** The medieval core on `cobblestones-soft`. Continuous curved paving follows the compound right bend with zero kerb encroachment. The **outer (left) crescent** builds a tall, dramatic curved canyon of narrow gables and arcades, punctuated by **Bakers' Alley** (`148 m`, left, autumn maple `pp_broadleaf_4` backdrop) and **Clockmaker's Alley** (`265 m`, left), plus a matching right-side alley at `74 m`. On the **inner (right) `R115` apex (`205 m`)**, **Tanners' Nook** steps back `3 m` with a broadleaf tree (`footprint: [0.6, 0.6]`) and bench so forward sightlines stay open through the tightest turn. Single `bunting` span at `160 m`.
5. **Market Square — Hero Precinct (`298 – 386 m`, straight, hero shot at `315 – 320 m`):** Road shifts to `brick-road` at `305 m`.
   - **Left (Market Square):** Layered European piazza: worn cobble square base (`inner: 3.0, outer: 27.5, lift: 0.12`), inner dressed-granite civic apron (`inner: 5.0, outer: 21.8, lift: 0.14`, `310–372 m`), and warm brick fountain medallion (`inner: 6.8, outer: 15.0, lift: 0.155`, `331–351 m`). **`pp_town_hall`** anchors the back centre (`s = 346 m`, `out = 21.2 m`, `turn_deg: 0`); **`pp_oldtown_fountain`** stands proud in the open forecourt (`s = 340.5 m`, `out = 10.2 m`) framed by 4 `pp_market_stall`s in two facing pairs, 3 benches, and 18 spectators. The `298–340 m` approach stays open for the `315–320 m` camera; continuous back-row buildings abut BOTH flanks of Town Hall (`323.5–337.4 m` and `354.8–361.0 m`, capped by windowed `pp_house_2`) so zero lawn peeks behind the square, while a **far-side wing** (`pp_house_2` + `pp_house_1` at `s = 373 m`, `out = 15.6 m` and `22.8 m`, `turn_deg: -90` facing `+along` = backward toward the rider) closes the square with windowed timber walls.
   - **Right (Market Row):** Continuous arcaded shopfront wall (`pp_oldtown_terrace_b`, `pp_shop_bike`, `pp_oldtown_arcade`, `pp_oldtown_terrace_a`, `pp_house_1`, `pp_shop_bakery`) framing the right third of the hero shot.
   - **Hero sightline lock (`315–320 m`):** Warm herringbone brick road foreground with crisp dark gutter and granite kerb; `pp_oldtown_fountain` and four stalls leading up to `pp_town_hall`'s clock tower on the left (street lamps kept at `308 m` and `364 m`, clear of the clock tower); arcaded Market Row on the right; `pp_church` bell spire (`422 m`, with churchyard trees pulled back to `out = 21.5 m`) and East Gate (`466 m`) closing the street ahead; snow-capped **Mount Penguin** unobstructed dead-centre above the roofline.
6. **Church Close, East Gate & Countryside Transition (`386 – 482 m`, `R220` left bend):**
   - **Left (Church Close, `386–444 m`):** Curved-stepped dry-stone churchyard walls (`pp_stone_wall*`, `out = 6.0 m`, central entrance gap `416–428 m`) enclose **`pp_church`** (`s = 422 m`, `out = 15.6 m`) with shade trees pulled back (`out = 17.5–21.5 m`) so its spire reads unobstructed from `315–320 m`.
   - **Right (Millers' Row, `386–444 m`):** Sweeping outside-of-bend frontage (`pp_house_3` rotated `180°` as corner anchor, `pp_oldtown_terrace_a/b`, `pp_oldtown_arcade`, `pp_house_1`).
   - **East Gate & Exit (`444–482 m`):** Asymmetric step-down cottages (`pp_house_1` left, `pp_house_2` right at `451.5 m`) lead to **`pp_oldtown_gate`** spanning **`466 m`**, flanked by perpendicular 2-segment stone town walls (`turn_deg: 90`, `out = 10.8–16.4 m`) and orchard trees. The wide town footway (`outer: 13.8`) ends cleanly under the curtain wall (`465.8 m`), continuing as an archway walkway (`3.0–4.15 m`) to the outer gate face (`469.2 m`), then stepping down via a `3.2 m` granite kerb ramp (`469.2–472.4 m`, `lift: 0.12 -> 0.0`) and a `6.6 m` flush granite gutter taper (`472.4–479.0 m`, `outer: 3.34 -> 2.4`) before `482 m` (mirrored at West Gate: taper `5603.0–5609.6 m`, kerb ramp `5609.6–5612.8 m`, archway walkway `5612.8–5616.2 m`, wide footway starting inside the curtain wall at `5616.2 m`).

## 5. New Models (Maximum 5)

All new assets are CC0 Blender glTFs in `godot/assets/penguin-pass/models/`, face **glTF `+Z`**, carry buried stone footings below `Y = 0.0` (`origin_at_base: false`, `lift_m: 0.0`), smooth shading with selective hard architectural creases, linear `COLOR_0 >= 0.27`, and reuse existing shared material textures in `godot/assets/penguin-pass/textures/` (`mat_alpine_stone.png`, `mat_alpine_plaster.png`, `mat_alpine_wood.png`, `mat_alpine_roof_slate.png`, `mat_alpine_roof_tile.png`, `mat_forged_iron.png`, `town_hall_copper.png`) rather than creating per-building texture duplicates.

| Model ID | Target W × D × H (m) above ground | Description & architectural contract | Tri budget | Max mats |
| --- | --- | --- | ---: | ---: |
| `pp_oldtown_gate` | `15.6 × 6.4 × 15.8` (footings to `-2.4`) | **Road-spanning fortified stone gatehouse** (spans local `X`, dual-faced for forward/reverse). Clear opening **`8.2 m` wide** (`X = -4.1..+4.1`) and **`7.2 m` crown / `>= 6.6 m` across `\|X\| <= 3.0 m`** (arch springline `5.8 m`). Battered granite piers, radial stone voussoirs, raised timber-and-iron portcullis teeth under crown, corbelled half-timbered upper watch-gallery with shuttered casements, steep hipped blue-slate roof, copper turret cupola, and stub side buttresses (`X = ±7.8 m`) to meet `pp_stone_wall`. Materials: AshlarStone, WarmPlaster, DarkTimber, SlateRoof, ForgedIron, CopperBrass. | `<= 7,000` (target `5,500–6,500`) | `6` |
| `pp_oldtown_terrace_a` | `6.0 × 8.0 × 11.8` (plinth to `-1.6`) | **Narrow gable-front half-timbered townhouse.** Plain flush party walls at `X = ±3.0 m` (zero side eaves overhang or side windows) for seamless abutting. Rusticated granite ground floor with arched doorway + bay window, jettied (`+0.30 m` `+Z`) parchment-plaster upper storey with dark oak framing, stepped gable parapet with attic hoist beam, alpine-green shutters, flower boxes, steep **weathered slate** roof. Materials: AshlarStone, ParchmentPlaster, AgedTimber, SlateRoof, WarmGlass, ShutterGreen. | `<= 5,000` (target `3,400–4,400`) | `6` |
| `pp_oldtown_terrace_b` | `6.4 × 8.0 × 10.6` (plinth to `-1.6`) | **Narrow eaves-front dormer townhouse.** Plain flush party walls at `X = ±3.2 m` (zero lateral overhang) to abut `terrace_a` and `arcade` cleanly. Sunlit ochre / faded-rose limewash stucco, stone fanlight doorway, wrought-iron second-floor Juliette balcony, slate-blue shutters, eaves-parallel steep **aged clay-tile** roof with twin pitched dormers and tall stone chimney. Materials: AshlarStone, OchreRosePlaster, AgedTimber, ClayTileRoof, WarmGlass, IronShutter. | `<= 5,000` (target `3,200–4,200`) | `6` |
| `pp_oldtown_arcade` | `8.0 × 8.4 × 12.6` (plinth to `-1.6`) | **Arcaded merchant house (*Laubenhaus*).** Plain flush upper party walls at `X = ±4.0 m`. Ground floor opens into three chamfered stone arches forming a `1.4 m`-deep shaded pedestrian loggia along `+Z` with recessed lit shopfronts and oak doors. Upper floors in sage-cream plaster with stone quoins, projecting second-floor timber oriel (*Erker*) bay, steep **weathered slate** roof with dormer and copper finial. Materials: AshlarStone, SageCreamPlaster, AgedTimber, SlateRoof, WarmGlass, IronCopper. | `<= 5,000` (target `3,800–4,800`) | `6` |
| `pp_oldtown_fountain` | `5.2 × 5.2 × 5.4` (footing to `-1.2`) | **Grand octagonal Market Square fountain (*Marktbrunnen*).** Two octagonal dark-stone steps, carved granite basin (`4.4 m` across) with heraldic relief panels and luminous turquoise-blue water plane, central fluted granite column with four forged-iron/bronze spouts, sculpted water-arc jets, upper catch bowl, and aged-bronze finial crest. Materials: CarvedGranite, DarkStoneSteps, FountainWater, ForgedIron, AgedBronze. | `<= 5,000` (target `2,600–3,600`) | `5` |

## 6. Paving Surfaces, Tints & Shader Details

Add two lightweight manifest texture entries in `godot/assets/manifests/ground.json` pointing at existing textures (`paving_flagstone` -> `plaza_flagstone.png`, `tile_m: 3.0`; `paving_granite` -> `plaza_granite.png`, `tile_m: 3.0`) alongside `road_cobble`:

| Paving layer | `surface` | `tint` (RGB) | `lift` (m) | Use |
| --- | --- | --- | ---: | --- |
| Flush granite gutter & gate tapers | `paving_granite` | `[1.0, 1.0, 1.0]` | `0.00` | `inner: 2.4, outer: 3.15` along town streets (`outer: 3.0` beside kerb ramps, and `3.34 -> 2.4` one-sided flush tapers at `5603.0–5609.6 m` and `472.4–479.0 m`) matching the kerb granite stone rows. |
| Gate kerb ramps | `paving_granite` | `[1.0, 1.0, 1.0]` | `0.12 <-> 0.00` | `inner: 3.0, outer: 3.34` over `3.2 m` outside each gate (`5609.6–5612.8 m` West, `469.2–472.4 m` East), easing smoothly via `lift`/`lift_end` into row C of the flush gutter. |
| Raised footway & terrace | `paving_granite` | `[0.81, 0.78, 0.72]` | `0.12` | `inner: 3.0, outer: 13.8` — running-bond aged granite blocks (`outer: 15.0` at Start Plaza, `18.0` in Church Close); stops inside the gate curtain walls (`5616.2 m` / `465.8 m`) with `3.0–4.15 m` archway strips inside each gate opening. |
| Market Square cobble base | `road_cobble` | `[0.82, 0.79, 0.74]` | `0.12` | `inner: 3.0, outer: 27.5` — warm worn European piazza cobbles across `298–386 m`. |
| Market Square civic inlay | `paving_granite` | `[0.88, 0.85, 0.79]` | `0.14` | `inner: 5.0, outer: 21.8` (`310–372 m`), topped by a `road_brick` `[0.84, 0.77, 0.72]` medallion (`lift: 0.155`, `331–351 m`) around the fountain. |
| Side alleys | `road_cobble` | `[0.76, 0.74, 0.70]` | `0.09` | `4.6 m` wide along street, `inner: 3.0, outer: 28.0` (`-0.03 m` below footway). |
| Pocket courtyards | `road_cobble` | `[0.76, 0.75, 0.70]` | `0.02` | `inner: 13.5, outer: 20.5` behind recessed Courtyard Pocket and Tanners' Nook only. |

**Paving shader behaviour** (driven by metric band coordinates `u = along_m`, `d_in = out - inner`, `d_out = outer - out`, calm at 800p with zero shimmer):
- **Kerb stones (`lift > 0.05`, `d_in < 0.34 m`):** Switch top border to dressed cool-grey granite blocks matching row C (`out = 3.0–3.34 m`) of the flush granite gutter, with subtle beveled highlight along the arris and cool AO on the vertical riser skirt; ramps fade `COLOR.a` smoothly to `0.0` at the flush end.
- **Gutter line (`lift <= 0.01`, `d_in < 0.65 m`):** `paving_granite` `[1, 1, 1]` stone rows keyed on absolute `out_m` (`2.4–2.7`, `2.7–3.0`, `3.0–3.34`) with a shallow drainage dish (`-10%` albedo, roughness `0.62`) and periodic dark forged-iron storm-grate bars every `14 m` along `u`.
- **Outer edging & ground contact (`d_out < 0.25 m` and skirt):** Header stone trim line + `-12%` damp contact AO at the base skirt where paving meets terrain or wall plinths.
- **Macro breakup:** Low-frequency world-space colour drift (`±5%` over `8–10 m`) and soft roughness contrast (`0.68` worn pedestrian centre vs `0.86` stone joints) to prevent repeating grids in motion.

## 7. Kit Roster (`old_town_*`)

Generated deterministically by `tools/old_town_kits.py`. Every street kit sets `"skip_terrain_pad": true`, `"parallel_to_road": false`, `"road_m": 10.0`, is unique to its side (avoiding curve mirroring), and stays `<= 100 m` with exact paving joins across `5602–6001.35 / 0–482 m`:

| Kit ID | Length (m) | Pinned at (`distance_m`, `side`) | Course coverage (m) | Role |
| --- | ---: | --- | --- | --- |
| `old_town_gate` | span | `5616` span; `466` span | West Gate; East Gate | `spans_road: true, snap_to_centerline: true` (`pp_oldtown_gate`) |
| `old_town_west_gate_l` | `70` | `5637` left | `5602–5672` | Entry taper, curtain-wall wing + lime tree, arrival terrace, garden court |
| `old_town_guild_l` | `90` | `5717` left | `5672–5762` | Merchant terraces, linden garden court under bunting (`5720 m`), bakery |
| `old_town_bend_outer_l` | `96` | `5810` left | `5762–5858` | Outer `R240` crescent, Merchant Alley (`5815 m`), garden break at `5845 m` |
| `old_town_finish_l` | `96` | `5906` left | `5858–5954` | Sprint boulevard frontage, walled linden garden, cheering fans |
| `old_town_start_plaza_l` | `89` | `5998` left | `5954–6001.35 / 0–42` | Seam-wrapping Start/Finish Plazetta; Start Arch clearance (`18 m`) |
| `old_town_high_street_l` | `80` | `82` left | `42–122` | Tight cobbled high street, bakery accent, walled garden court |
| `old_town_bakers_alley_l` | `80` | `162` left | `122–202` | Outer `R240`/`R115` curve, Bakers' Alley (`148 m`) w/ autumn maple |
| `old_town_cobble_crescent_l` | `96` | `250` left | `202–298` | Tall outer `R115`/`R240` crescent, Clockmaker's Alley (`264 m`) |
| `old_town_market_square_l` | `88` | `342` left | `298–386` | Hero Market Square: Town Hall, `pp_oldtown_fountain`, 3 stalls, far wing |
| `old_town_church_close_l` | `58` | `415` left | `386–444` | Walled churchyard, `pp_church` (`422 m`), linden & broadleaf trees |
| `old_town_east_gate_l` | `38` | `463` left | `444–482` | Verger's house, mossy wall wing, orchard trees, one-sided exit taper |
| `old_town_west_gate_r` | `70` | `5637` right | `5602–5672` | Entry taper, curtain-wall wing, arrival terrace, West Alley (`5658 m`) |
| `old_town_guild_r` | `84` | `5714` right | `5672–5756` | Merchant terraces, `pp_house_3`, garden break under bunting (`5720 m`) |
| `old_town_courtyard_r` | `100` | `5806` right | `5756–5856` | Recessed Courtyard Pocket (`5758–5778 m`), inner `R240`, garden at `5845 m` |
| `old_town_finish_r` | `98` | `5905` right | `5856–5954` | Sprint boulevard arcades, walled garden, bakery, cheering fans |
| `old_town_start_plaza_r` | `89` | `5998` right | `5954–6001.35 / 0–42` | Seam-wrapping Start/Finish Plazetta; Start Arch clearance (`18 m`) |
| `old_town_high_street_r` | `80` | `82` right | `42–122` | Cobbled high street, South Alley (`80 m`), walled garden break |
| `old_town_bend_inner_r` | `74` | `159` right | `122–196` | Curve-scaled inner `R240`/`R115` row, garden court under bunting (`160 m`) |
| `old_town_tanners_nook_r` | `64` | `228` right | `196–260` | Inner `R115` breather pocket (`200–225 m`) w/ wall, tree, bench |
| `old_town_market_approach_r` | `48` | `284` right | `260–308` | Tight curved frontage leading into Market Row |
| `old_town_market_row_r` | `78` | `347` right | `308–386` | Hero right backdrop opposite Market Square (arcades, bike, bakery) |
| `old_town_millers_row_r` | `58` | `415` right | `386–444` | Sweeping `R220` outer row w/ `pp_house_3` corner anchor |
| `old_town_east_gate_r` | `38` | `463` right | `444–482` | Step-down chalet, mossy wall wing, orchard trees, one-sided exit taper |

Keep existing `bunting` (`pp_bunting_span`, `side: "span"`) only at `5720 m`, `5845 m`, and `160 m` (omitted from Market Square and Start Arch).

## 8. Whole-Town Performance Budget

Authored totals across the full `~880 m` town (`5599–6001.35 / 0–482 m`), tuned for Steam Deck (`150–180` building target) and prioritizing low-material workhorses (`<= 6` mats):

| Category | Target / Cap | Authored breakdown & draw-call discipline |
| --- | ---: | --- |
| **Buildings (total)** | **`180`** (`150–180`) | `pp_oldtown_arcade` 41, `pp_house_2` 41, `pp_oldtown_terrace_b` 32, `pp_oldtown_terrace_a` 30, `pp_house_1` 17, `pp_house_3` 6, `pp_shop_bike` 5, `pp_shop_bakery` 4, `pp_oldtown_gate` 2, `pp_town_hall` 1, `pp_church` 1. |
| **High-material props** | Strict caps | `pp_market_stall` (12 mats): **4** (all in Market Square); `pp_shop_bakery` (13 mats): **4**; `pp_shop_bike` (10 mats): **5**; `pp_bunting_span` (10 mats): **3**; `pp_bench_planter` (8 mats): **16**. |
| **Street lamps** | **`56`** (`<= 65`) | `pp_street_lamp` (4 mats) staggered every `28–32 m` per side (`out = 3.55 m`); automatic `town-lamps` disabled. |
| **Spectator fans** | **`113`** (`<= 120`) | Concentrated at Start/Finish Forecourt, Market Square/Row (18 in Square + 10 on Market Row), pockets, and bends; automatic crowds disabled by `paved-street`. |
| **Walls & trees** | `35` walls / `27` trees | `pp_stone_wall*` (1 mat) for Church Close, 2-segment perpendicular gate walls, walled townhouse gardens, and alley rear walls; `pp_harbour_lime_1` (11) & `pp_broadleaf_1/2/4` (16) with `footprint: [0.7, 0.7]`. |
