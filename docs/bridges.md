# Bridges

Sizes of the bridge models placed by `crossings` in `route.json`. The JSON
fields are in [course.md](course.md).

## Sizes

All values are metres. Lengths and openings are for the model at scale 1.

| `style` | Model | Model length | Allowed `length_m` | Deck above model origin | Best `drop_m` | Clear road width |
| --- | --- | --- | --- | --- | --- | --- |
| `stone-arch` | `pp_bridge` | 11.6 | 5.8 to under 26, tiled | 2.15 | 2.15 | 6.4 |
| `stone-arch` | `pp_bridge_half` | 5.8 | tiled with the above | 2.15 | 2.15 | 6.4 |
| `covered-wood` | `pp_bridge_covered` | 18 | 13.5–26.1 | 3.0 | 3.0 | 6.4 |
| `iron-truss` | `pp_bridge_truss` | 32 | 24–46.4 | 4.0 | 4.0 | 6.6 |
| `viaduct` | `pp_viaduct` | 44 | 33–63.8 | 26, scaled to 19.5–37.7 | 19.5–37.7 | 6.4 |

- The deck always sits flush with the road surface, 0.08 m above the centreline.
- Scaled models stretch along the road by `length_m / model length`, between
  0.75 and 1.45. Width never changes.
- Only the viaduct also stretches vertically, by `drop_m / 26` in the same
  range. For every other style `drop_m` moves only the ground under the bridge.
- A `stone-arch` crossing with `length_m` of 26 or more, or `drop_m` of 12 or
  more, becomes a viaduct. It then needs a viaduct length, so 26–33 m fails lint.

## Openings under the deck

Positions are measured from the middle of the bridge. Multiply along-road
values by the length scale, and viaduct heights by the height scale.

| Model | Openings | Solid supports | Clearance |
| --- | --- | --- | --- |
| `pp_bridge` | One centred arch, 8.7 wide | 1.45 at each end | Crown 1.62 above the origin |
| `pp_bridge_half` | One centred arch, 4.36 wide | 0.72 at each end | Crown 1.18 above the origin |
| `pp_bridge_covered` | 14.4 between abutments | 1.8 at each end, reaching 3.5 below the origin | Underside 2.44 above the origin. About 5.8 headroom over the deck |
| `pp_bridge_truss` | 27.6 between abutments | 2.2 at each end, reaching 4.5 below the origin | Girders 3.05 above the origin. About 5.9 headroom over the deck |
| `pp_viaduct` | Four arches, each 9.2 wide, centred at ±5.4 and ±16.2 | Piers 1.6 wide at 0 and ±10.8, and 1.2 at each end | Arches spring at 17.0 and crown at 21.6 above the origin |

**The middle of a viaduct is a pier.** To run a road or river under it, aim
for an arch centre, or shift the crossing by `5.4 × length scale` metres.

## Tiling short stone arches

Short `stone-arch` crossings are built from full and half pieces at scale 1,
overlapping by at least 0.6 m. The layout with the fewest pieces wins, then
the one with the least total length. Any length from 5.8 up to 26 can be tiled.

| `length_m` | Layout |
| --- | --- |
| 5.8 | One half |
| 11.0 | Two halves |
| 11.6 | One full |
| 16.8 | One full, then one half in the direction of travel |
| 22.6 | Two full |

Use one of those lengths when you can. Other lengths push the pieces further
into each other, which can leave masonry standing in the channel.

## Ground and water under a bridge

On ordinary terrain the engine cuts a notch under each crossing.

| | Viaduct notch | Other bridges |
| --- | --- | --- |
| Floor | `drop_m` + 1.5 below the deck | `drop_m` below the deck |
| Reach to each side of the road | 28, plus 14 of blend | 8.4, plus 3.8 of blend |

The notch is inset from the ends of the deck so its edges hide in the
abutments. A viaduct notch at least 8 m deep opens into a wider gorge. Where a
viaduct passes over another part of the road, the floor stops at the lower
roadbed.

The engine adds creek props across the middle of the crossing. It leaves them
out when the middle is within 6 m of an authored river, or when the floor is
at most 2 m above `water_table_y`.

On [trough](trough.md) terrain, `covered-wood` and `iron-truss` cut at least
3 m and 4 m. The floor sits 0.2 m below `drop_m` and is held up under the deck
so piers stay grounded. A drop over 10 m opens a gorge that wanders away from
the bridge.

## Lint rules

- Grade on the deck is within ±3.5%.
- The road is straight or curves with a radius of at least 200 m. Aim above 300 m.
- `length_m` fits the model (`crossing-mesh`).
- A crossing covers every stretch of road over a river, with about 0.5 m to spare.
- Where the road crosses itself, the upper leg is at least 10 m higher and on a
  crossing, or the lower leg is in a rock tunnel.

Code: `crates/pp-course/src/bridge_span.rs`,
`crates/pp-world-mesh/src/bridges.rs`, `crates/pp-world-mesh/src/terrain/mod.rs`,
and `tools/models/pp_bridge*.py` with `pp_viaduct.py`.
