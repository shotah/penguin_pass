# Alpine Village Architecture Kit

Specification for Penguin Pass's handcrafted valley-village buildings, landmarks,
and start/finish gantry. Every prop in this kit belongs to the `penguin-pass`
pack (`godot/assets/penguin-pass/models/`), follows the handcrafted stylized
art direction in [`art-direction.md`](art-direction.md), and satisfies
the Blender-to-Godot contract in [`blender-assets.md`](blender-assets.md).

Visual north star: [`docs/img/art/concept-valley-village.jpg`](img/art/concept-valley-village.jpg).

## Shared Visual Language

All kit slices must read as parts of the same alpine valley village—consistent
scale (`1 unit = 1 m`), bold chunky timberwork that reads cleanly at 1280×800,
deep eaves and recessed openings, and cohesive alpine colour harmony:

| Material / surface | sRGB palette | Notes |
| --- | --- | --- |
| Foundation stone (granite ashlar) | `#7A838E` – `#98A2AD` | Battered stone plinths with beveled water-table caps |
| Warm cream plaster | `#EFE6D4` – `#E5D6BC` | Primary wall finish on houses & chapel |
| Ochre / sunlit stucco accent | `#DFB37A` – `#D49E62` | Winery & secondary facade warmth |
| Warm alpine oak / chestnut timber | `#7C5334` – `#9E6D44` | Posts, eaves, balconies, gable framing, pergola |
| Weathered slate roof | `#3B485B` – `#4C5C73` | Steep pitched roofs (houses, church spire/nave) |
| Warm terracotta tile roof | `#B0573E` – `#C66C4F` | Farmhouse & winery roof variety |
| Forged iron & dark trim (`ink`) | `#243044` – `#2B3950` | Strictly `>= 0.18` sRGB luminance; never crushed black |
| Warm lit window panes / brass | `#F4D484` / `#FFD166` (`sun`) | Subtle sunlit glass, clock face, finials, flags |
| Accent bunting & shutters | `#F08A4B` (`ember`), `#3E786B` (alpine green), `#547FA0` (slate blue) | Cheerful travel-poster focal accents |

## Technical Contract (Every Model)

1. **Blender 5.3 headless script** under `tools/models/`, exporting `.gltf` +
   `.bin` to `godot/assets/penguin-pass/models/` and reusing shared 512×512
   material-named seamless textures (`<material>_<variant>.png`) in
   `godot/assets/penguin-pass/textures/` per [`blender-assets.md`](blender-assets.md#textures)
   (do not mint per-building duplicate textures on new or revised passes; the
   per-slice prefixes in the table below reflect the original initial export).
2. **Opaque stylized PBR:** `alphaMode: "OPAQUE"`, `doubleSided: false`,
   authored per-surface roughness and metallic values (plus optional
   normal/roughness maps) matching the material table in
   [`art-direction.md`](art-direction.md) (chalky plaster and dry stone matte,
   weathered timber satin-matte, iron/brass metallic, glass low-roughness), with
   texture sRGB luminance kept within `0.18..0.88`.
3. **Vertex colour AO (`COLOR_0`):** linear `COLOR_0` baked for ground contact,
   under-eave shade, and recessed windows; never export `COLOR_1`.
4. **Grounding on sloped meadows & roadsides:** every structure's ground contact
   sits at **`glTF Y = 0.0 m`** with a **buried stone foundation root** extending
   below `Y = 0.0 m` (`-2.40 m` for the road-spanning start arch; `-1.20 m` for
   village buildings, walls, and fountain). Every manifest entry therefore uses
   **`origin_at_base: false`** and **`lift_m: 0.0`**.
5. **Verified geometry:** `up_axis: "Y"`, zero node transforms, outward normals
   checked programmatically in glTF space, and at least one clean Cycles preview
   PNG saved under `tools/models/previews/`.

## Breakdown by Slice

Each slice is intentionally small (1–2 models) so it can be authored, visually
reviewed, and iterated independently.

| Slice | Script | Models | Target footprint & height | Budget | Texture prefix |
| --- | --- | --- | --- | --- | --- |
| **A — Grand Start Arch** | `tools/models/pp_start_arch.py` | `pp_start_arch` | Spans 6 m road (`>= 7.0 m` clear width, `~5.0 m` vertical clearance, total `~8.6 m` tall), buried piers to `Y = -2.40 m` | 900–1,600 tris | `start_arch_*.png` |
| **B — Village Houses** | `tools/models/pp_houses.py`, `tools/models/pp_house_3.py` | `pp_house_1`, `pp_house_2`, `pp_house_3` | `pp_house_1`: ~`8.0 × 6.8 m`, `~7.6 m` tall classic chalet w/ timber balcony; `pp_house_2`: ~`6.4 × 8.2 m`, `~9.2 m` tall taller twin-gable townhouse/bakery; `pp_house_3`: stone-plinth lane house (`pp_house_3.py`); buried plinths to `Y = -1.20 m` (house 3 to `Y = -3.4 m`) | 700–1,300 tris each | `house_*.png` |
| **C — Village Church** | `tools/models/pp_church.py` | `pp_church` | Nave ~`8.5 × 13.5 m`, steep slate roof + tall square bell tower & faceted alpine spire reaching `~21–23 m` tall (valley beacon visible from the switchbacks); buried plinth to `Y = -1.20 m` | 1,200–2,000 tris | `church_*.png` |
| **D1 — Valley Farmhouse** | `tools/models/pp_farmhouse.py` | `pp_farmhouse` | ~`12.5 × 9.5 m`, `~8.8 m` tall broad stone-and-timber barn/farmhouse w/ hayloft overhang & terracotta roof; buried plinth to `Y = -1.20 m` | 900–1,600 tris | `farmhouse_*.png` |
| **D2 — Hillside Winery** | `tools/models/pp_winery.py` | `pp_winery` | ~`11.0 × 8.5 m`, `~7.8 m` tall ochre stucco & stone winery w/ vaulted cellar arch, timber pergola & stacked oak barrels; buried plinth to `Y = -1.20 m` | 900–1,600 tris | `winery_*.png` |
| **E — Village Walls & Square** | `tools/models/pp_village_props.py` | `pp_stone_wall`, `pp_fountain` | `pp_stone_wall`: modular `6.0 m` dry-stone alpine wall (`0.85 m` thick, `1.15 m` above ground + `-1.20 m` buried root) with stone capstones & end piers; `pp_fountain`: `2.6 × 1.6 m` carved granite village water trough & pillar spout (`1.9 m` tall + `-0.80 m` buried footing) | 180–550 tris each | `village_props_*.png` |
| **F — High-alpine roadside & summit** | `tools/models/pp_log_cabin.py`, `pp_snowman.py`, `pp_gondola_pylon.py`, `pp_alpine_railings.py` | `pp_log_cabin`, `pp_snowman` / `pp_snowman_b`, `pp_gondola_pylon_bare`, `pp_alpine_parapet`, `pp_pass_bollards`, `pp_timber_guardrail` | Forest and summit `alpine_cabin` kits use `pp_log_cabin`; `pass_summit` stages twin snowmen; lift-line kits may use bare `pp_gondola_pylon_bare` towers; zone `parapet` / `pass-bollards` / `timber-rail` furniture spawns the modular alpine railing kit (`pp_alpine_railings.py`, `4.0 m` tiles, flippable `_b` variants) | per script stats in [`assets.md`](assets.md) / `SOURCE.md` | shared alpine material textures |

## Placement Plan on Flagship Penguin Pass

- **Valley Base Village (km 0.0 – 1.8 & km 24.0 – 25.0):**
  - `pp_start_arch` spans the km 0.0 start/finish line in the village centre.
  - `pp_church` anchors the village square beside the road so its spire acts as
    a spatial reference from the upper switchbacks.
  - `pp_house_1`, `pp_house_2`, and `pp_house_3` line the village lane (`village`
    and `alpine_chalet_row` kits) with varied rotations and `pp_stone_wall`
    roadside garden borders (runtime openings in front of each house door), plus
    `pp_fountain` in the small plaza. The snowy summit (`pass_summit`) adds twin
    `pp_snowman` / `pp_snowman_b` mascots beside the obelisk plaza; forest and
    ridge `alpine_cabin` kits place `pp_log_cabin` beside the gorge climb and
    upper pass. Gondola ridge kits may use `pp_gondola_pylon_bare` on the line.
  - `pp_farmhouse` and `pp_winery` sit on the sunny valley outskirts & lower
    foothill terraces just before the climb kicks up and along the fast valley
    sprint return.
- **Replaces:** the old Quaternius medieval village buildings (`house_1..4`,
  `inn`, `stable`, `blacksmith`, `sawmill`, `bell_tower`, `well`) in
  `crates/pp-godot/src/world/landmarks.rs` (`build_village_models`).
