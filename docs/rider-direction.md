# Rider and bike direction

Follow-up visual and content plan for `crates/pp-rider`, scheduled **after**
the [25 km flagship Penguin Pass](flagship-penguin-pass.md) course and alpine
visual overhaul ship. Technical mesh, IK, and animation contracts stay in
[rider.md](rider.md); world colour and silhouette rules stay in
[art-direction.md](art-direction.md).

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

Variance should come from **expanding `pp-rider`'s parameterized part builders**
(`BikeKind`, `RiderSpecies` / `RiderBuild`, `HelmetStyle`, jersey graphic
patterns)—or, only if a future hero head/helmet truly needs sculpted detail,
swapping individual `PartId` meshes on top of the exact same 22-part transform
rig.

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
| **Emperor Penguin** | Chunky, determined stylized penguin in cycling bibs and tiny cap/goggles, flippers on the hoods, webbed feet clipped into the pedals | Summit the 25 km flagship Penguin Pass |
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

1. **R1 — `BikeKind` frame & wheel variants** in `crates/pp-rider/src/bike.rs`
   (All-Rounder, Aero, Gravel, Classic Steel) + Bike selector row in settings
   (`pp-session`, `pp-view`).
2. **R2 — Expanded human cast & graphic kit patterns** (builds, skin tones,
   hair/helmet variants, sash/hoop/chevron jersey geometry).
3. **R3 — First flagship unlockable rider: Emperor Penguin** (tied to the 25 km
   Penguin Pass summit badge), plus the `Bot riders: Classic / All` preference.
4. **R4 — Fun character pack & TT / Outrun bikes** (Goblin, Orc, Yeti, Cyber
   Rider, TT frame, Outrun frame paired with the hidden Synthwave course).
