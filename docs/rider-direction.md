# Rider and bike direction

In-repo rider and human look work is authored and judged by
`grok-5-beta-high` (see [art-direction.md](art-direction.md)).

Follow-up visual and content plan for `crates/pp-rider`, scheduled **after**
the shipped [Penguin Pass](course.md) alpine flagship and its visual
overhaul landed. Technical mesh, IK, and animation contracts stay in
[rider.md](rider.md); world colour and silhouette rules stay in
[art-direction.md](art-direction.md).

Human riders move to the organic look in [people-style.md](people-style.md)
after the crowds. Where the two disagree on how a human body is shaped or
skinned, that doc wins. The pose solver and the bikes stay as described here.

## Keep `pp-rider` in Rust

Do not throw away the procedural Rust rig. `pp-rider` already owns the hardest
parts cleanly:

- 22 rigid parts driven by deterministic two-bone IK at ~420 ns per frame,
  locking cleats to pedals and hands to bars across seated, standing, tucked,
  and foot-down postures.
- Zero external skeletal-rigging breakage, 59 unit tests, and instant material
  recolouring via `StyleColor`.
- Its crisp flat-colour panels and subtle bib/frame sheen already sit inside
  layer 2 of [art-direction.md](art-direction.md)'s visual hierarchy.

Variance comes from **Blender-authored multi-part `.glb` presets** registered in
`godot/assets/manifests/cast.json` (`pp_bike_*`, `pp_rider_*` under
`godot/assets/penguin-pass/models/`), with `pp-rider`'s parameterized builders
and `Kit` / `KitPattern` overrides kept as the fallback when an asset is missing.
The pose solver, `saddle` / `cockpit` ergonomic fit offsets, and 22-part IK
contract are unchanged—only the visible meshes swap. Future hero detail can still
replace individual `PartId` geometry on top of the same transform rig.

## Two-tier rider cast: grounded defaults, joyful unlocks

Keep the default face of Penguin Pass sporty, cohesive, and credible to indoor
cyclists—then reward milestones with unforgettable unlockable characters.

### Tier 1 — Core human cast (default, bots, Steam storefront)

- Keep **Nils** and **Sigrid** as the starting pair.
- Add 2–3 additional grounded builds (for example: tall climber, compact
  sprinter, stocky puncheur) with selectable skin tones, hair silhouettes
  (short, bun, ponytail, beard), and helmet shapes (vented road, aero shell,
  classic casquette cap).
- Upgrade jerseys from pure flat bands to a few crisp **graphic kit patterns**
  (hoops, diagonal sash, mountain chevron, polka dots) built as clean
  colour-split geometry panels—still zero noisy cloth textures.

### Tier 2 — Unlockable character riders (badges and milestones)

Earned through riding achievements so they feel like trophies rather than tone
drift:

| Rider | Silhouette & personality | Suggested unlock |
| --- | --- | --- |
| **Emperor Penguin** | Chunky, determined stylized penguin in cycling bibs and tiny cap/goggles, flippers on the hoods, webbed feet clipped into the pedals | Summit the Penguin Pass flagship |
| **Goblin** | Compact hunched aero build, pointed ears poking beneath a tilted helmet, cheeky brow under shades | Sprint or climb-record badge |
| **Orc** | Broad-shouldered powerhouse sprinter, prominent jaw/tusks below sunglasses, heavy cadence silhouette | Peak-power / KOM-effort badge |
| **Alpine Yeti** | Broad snow-furred mountain climber in a bright orange beanie and scarf | Winter / snow-weather elevation badge |
| **Retro Cyber-Rider** | Sleek visored aero helmet, matte dark-indigo suit with subtle cyan/coral trim | Unlock alongside the hidden Outrun / Synthwave course |

### Art-direction guardrails for every rider

1. **Same silhouette & matte-panel grammar.** Non-human riders use the exact
   same clean faceted/stylized forms and colour discipline as Nils and Sigrid—no
   photoreal skin, no noisy fur textures, no clashing neon cartoons.
2. **Same 22-part IK contract.** Feet stay locked to pedals, hands stay locked to
   hoods/drops, and Chase/Handlebar cameras keep working without per-character
   hacks.
3. **Peloton tone control.** Add a simple settings toggle (`Bot riders: Classic`
   vs `All unlocked`) so players who want a realistic human peloton can keep
   bots classic even while riding as a Penguin or Goblin themselves.

## Bike variance

The bike sits dead centre in the chase camera for 30–90 minutes. Adding a
`BikeKind` selector in `pp-rider` gives high visual variety with minimal
engineering risk:

| Bike (`BikeKind`) | Visual silhouette | Pairing / unlock |
| --- | --- | --- |
| **All-Rounder Road** *(current)* | Classic climbing frame, mid-depth rims, drop bars | Default |
| **Aero Race** | Deep 60 mm carbon rims, bladed tubes, dropped seatstays, integrated bar | Speed or sprint badge |
| **Gravel / Adventure** | Wider 42 mm tan-wall tyres, flared drop bars, compact frame bag and saddle pack | Unlocked early; natural match for Trail courses |
| **Classic Steel Climber** | Thin cylindrical lugged tubes, silver spoked rims, tan saddle and bar tape | Alpine climbing / ascent badge |
| **TT / Triathlon** | Solid rear disc wheel, deep front rim, aero basebar + extensions (tuck uses aero extensions) | Time-trial / threshold workout badge |
| **Outrun Light-Cycle** *(planned)* | Matte dark-indigo aero frame with restrained glowing cyan or amber rim edge lines | Hidden Synthwave course unlock |

### Honesty rule (physics vs. cosmetics)

Matching [arcade.md](arcade.md): **bikes and riders are cosmetic.** Your watts,
`RiderProfile` weight/CdA/Crr, FIT recording, Strava uploads, and multiplayer
fairness never become pay-to-win or stat-gated behind an unlocked frame or
species.

## Phased follow-up (after flagship Penguin Pass)

Status against the plan above. Technical detail lives in [rider.md](rider.md).

| Phase | Planned | Status |
| --- | --- | --- |
| **R1** | `BikeKind` frame and wheel variants (All-Rounder, Aero, Gravel, Classic Steel) plus a bike selector | **Done.** Five cosmetic [`BikeKind`](../crates/pp-rider/src/bike.rs) ids, shared rig geometry, and the **Rider & bike** screen (`◀ Bike ▶` row). Settings key `bike` (default `all-rounder`). |
| **R2** | Expanded human cast and graphic kit patterns | **Done.** Five Tier-1 humans (`nils`, `sigrid`, `henrik`, `maya`, `tomas`) with six [`HelmetStyle`](../crates/pp-rider/src/build.rs) and six [`HairStyle`](../crates/pp-rider/src/build.rs) variants, plus five geometric [`KitPattern`](../crates/pp-rider/src/style.rs) panels on the jersey. |
| **R3** | Emperor Penguin and `Bot riders: Classic / All` | **Done.** Tier-2 **Emperor Penguin** (`penguin`) in the player cast; Settings row **Bot riders** (`bot_riders`, default `classic`) keeps bots on Tier-1 humans unless set to `all`. |
| **R4** | Character pack, TT bike, Outrun Light-Cycle | **Partly done.** **Goblin**, **Orc**, **Alpine Yeti**, **Cyber-Rider**, and the **TT / Triathlon** frame (`tt`) ship in [`RiderPreset::all()`](../crates/pp-rider/src/build.rs). **Outrun Light-Cycle** for the hidden Synthwave course remains **planned** (no `BikeKind` yet). |
| **R5** | Blender bike and rider `.glb` library | **Done (assets).** `pp_bike_*` and `pp_rider_*` CC0 meshes are exported under `godot/assets/penguin-pass/models/` and indexed in `godot/assets/manifests/cast.json`; Godot loads them through `rider.rs` with procedural fallback intact. |

Unlock badges tied to summit, sprint, and course milestones are still a product follow-up; every rider and frame in the table above is selectable in **Rider & bike** today. The honesty rule and art-direction guardrails above are unchanged: bikes and riders stay cosmetic.
