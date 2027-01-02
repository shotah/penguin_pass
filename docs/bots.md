# Bots

`pp-bots` puts the pinned cast on the road. It does not draw, talk to a trainer, or link Godot. The session ticks it. The front end draws the slice from `riders`.

Distance is the same odometer as the player: metres from the start line, still increasing after each lap. Grade comes from the course. Slot `0` is the left asphalt edge and slot `7` is the right paved edge. The player starts in slot `6`, the middle of the right-hand lane. Bots use the same paved slots `0`..=`7`.

The bike model is `pp-course`'s. Each bot has a body mass, a 9 kg bike, rolling resistance 0.004, and a drag area near the player's 0.32 m². Power goes in, acceleration comes out. A bot slows on the climb and runs on the descent because the forces say so.

## What the session calls

Build the field when the course loads. `count` picks how many of the twelve cast members ride: 4, 8, 12, or 0 for an empty road. The seed only sets each rider's wave phase and a ±12 m start jitter. Names, kits, cosmetic bike frames, presets, and watts come from the cast table. `BotConfig::all_riders` mirrors settings `bot_riders`: `classic` keeps every bot on a Tier-1 human preset; `all` swaps five cast slots to Tier-2 characters (Penguin, Goblin, Orc, Yeti, Cyber-Rider) per [bot-cast.md](bot-cast.md). The session sets `BotConfig::power_scale` from the rider's FTP, mass, and `bot_power_pct`.

```text
peloton = Peloton::new(&course, seed, BotConfig::default())
```

Each frame, in this order:

```text
factor = peloton.draft_factor(&player)     # player still at the start of the frame
profile.cda_m2 = settings.cda_m2 * factor  # a copy, never written back
frame  = ride.step(dt, &sample)
player = PlayerInput {
    total_distance_m: frame.distance_m,
    speed_mps: frame.speed_mps,
    power_w: the watts just applied,
    slot: eased lane fraction, 0.0..=7.0,
    mass_kg: body mass, not including the bike,
}
events = peloton.tick(dt, &player)
```

`draft_factor` is the number to multiply the player's drag area by. It is 1 when nobody ahead is close enough to shelter them. Apply it to a fresh copy of the settings profile every frame, the same way a powerup's drag scale is applied.

`tick` ignores a zero, negative, or non-finite `dt`. A hitch longer than 60 s is clamped. Inside the tick the step is split into pieces of at most 1/120 s, and the player's distance is walked from `end - speed * dt` up to the sample, so a 30 Hz frame and a 120 Hz frame of the same motion stay close. A 90 s flat ride at a steady 8 m/s agrees within 8 m and 0.2 of a slot between those two rates.

`count: 0` builds an empty field. `tick` returns nothing and `draft_factor` stays 1.

## The cast

The same twelve riders appear on every course, in order: Signe, Lars, Linnea, Otto, Freya, Hugo, Ingrid, Peder, Astrid, Jonas, Hanna, Leif. Count 4 is the first four. Count 8, the default, is the first eight. Count 12 is the whole cast. Settings may still store 0–24; counts above twelve still mean twelve on the road. Nobody is retired or respawned: ids and names stay stable for the whole ride.

Each rider holds a flat watts per kilogram on level ground, a hill bias on uphills only, a personal slow power wave, a passing manner, and a home lane. Power on an uphill is:

```text
uphill      = clamp(grade_pct / 8, 0, 1)
wave        = 1 + surge * sin(phase)
flat_wkg    = cast_flat_wkg * power_scale
watts       = mass_kg * flat_wkg * (1 + climb_bias * uphill) * wave
```

Pack `power_scale` defaults to `1.0` (the authored cast table). The tag shows the scaled `flat_wkg`. Instantaneous `power_w` moves with grade and the wave, then caps at 900 W. The pack does not follow the player's live watts. Full tables at scale `1.0` and personalities live in [bot-cast.md](bot-cast.md).

Rider `i` of `n` starts at `(i + 0.5) / n` of the lap, plus seed jitter. With even spacing, the default eight land near 300 m, 900 m, and so on around the lap. Nobody starts on the player's wheel.

## Draft

`draft(gap_m, slot_offset)` is the follower's drag area as a fraction of their normal drag area. `gap_m` is how far ahead the leader is, on the odometer. `slot_offset` is the absolute difference of the two eased slots.

| | Drag-area factor |
| --- | --- |
| 0 m to 3 m, same slot | 0.73 |
| Same slot, fading from 3 m to 12 m | 0.73 up to 1, on a smoothstep |
| 12 m or more, or level, or ahead | 1 |
| One slot to the side | half of the saving that the gap would have given |
| Two slots to the side | 1 |

Several riders ahead do not multiply. The follower keeps the smallest factor. Bots draft each other and the player with this same function. `Peloton::draft_factor` is that minimum for the player.

## Lanes

A bot has a home slot and eases toward a target. The ease is an exponential with a 0.34 s time constant.

Passing manners sit on the same slot ease and same-slot gap as before:

| Manner | When the move starts |
| --- | --- |
| `patient` | Closing above 0.3 m/s, look-ahead `(10 + closing * 1.4)` m, clamped 12–36 |
| `early` | Closing above 0.15 m/s, 1.8× that look-ahead, clamped 20–64 |
| `cutting` | Early look when overtaking the player, patient for everyone else; destination is the clear paved slot nearest the player's slot, held until 18 m ahead, then home |

Two riders in the same slot stay at least two bike lengths apart (3.6 m). Side by side in neighbouring slots is allowed. A bot on the player's slot steps off inside 3.6 m.

## What a rider looks like

Each rider has a stable id, a fixed name, body mass, preset id, kit id, and cosmetic bike frame id (`all-rounder`, `aero`, `gravel`, `classic-steel`, or `tt`). By default the preset is one of the five Tier-1 humans (`nils`, `sigrid`, `henrik`, `maya`, `tomas`). With **Bot riders: All** in Settings (`bot_riders = "all"`), five peloton slots use Tier-2 presets instead; the player can still ride any character in **Rider & bike**. Cadence is `76 + 4 * W/kg`, minus `1.7` rpm per percent of uphill grade, plus a personal offset, clamped 55–110. Standing is a short flag on a steep grade or when the rider's wave peaks on a grade of at least 2%.

## Events

| Event | When |
| --- | --- |
| `Passed { id, name }` | The player was behind this bot and is now ahead. They were within 60 m. |
| `PassedBy { id, name }` | This bot was behind the player and is now ahead. Same 60 m window. |

The same bot will not raise another pass for 4 s.

`nearest_ahead` and `nearest_behind` return the bot and a positive gap in metres. The slice from `riders` is in id order, not road order.

## What the game draws

For each entry in `riders()`:

- Place the bike with `course.position_at(total_distance_m)`.
- Set the lateral offset from `slot` the same way the player's eased slot is turned into metres.
- Build the body from `preset`, `kit`, and `bike`.
- Drive the legs from `cadence_rpm`, the speed, and `standing`.
- `name` and `pace_wkg` feed the floating tag.

The HUD riders chip and neighbour card use the same listing as
ride-together: pace bots (and remote humans when a room is open) feed
`group_ride_hud` through `play.bots`. Other riders whose lap-wrapped
gap is within 1.5 km ahead or behind appear on the card, at most 8
others, furthest ahead at the top and furthest behind at the bottom,
with a You row in the middle showing the local rider's current watts.
If nobody is inside 1.5 km, the chip stays a pill and the card rows
hide. Bot rows still append current watts after the signed gap; human
rows stay gap-only. When the minimap is on, that chip sits below the
map.

Draw other riders whose straight-line gap is within 380 m (appear inside
350 m, hide beyond 380 m). Beyond 150 m the mesh still moves every frame
but posing runs at 20 Hz.

## Config

```text
BotConfig {
    count: 8,            // 0 turns the field off; 1–12 select cast size; above 12 is still twelve
    all_riders: false,   // classic human presets only
    power_scale: 1.0,    // 1.0 is the authored cast table; clamped 0.01..=3.0 when built
}
```

`BotConfig::default()` is the row above. [`Peloton::set_power_scale`](../crates/pp-bots/src/peloton.rs) can shift the whole field mid-ride with the same sanitize and clamp.