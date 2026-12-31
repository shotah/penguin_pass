# Steam store copy (Penguin Pass)

Ready-to-paste sections for Steamworks. Pricing: **Paid Early Access ($4.99 USD)** (planned **$9.99 USD** at 1.0). Licence: **MIT** (see `LICENSE`).

<!-- Short description character count: 208 (Steam limit 300) -->

## Short Description (paste block)

```text
Native indoor cycling game for smart trainers—one-time purchase, no subscription, no account. Ride offline with real hill resistance, structured ERG workouts, and simulated power when no trainer is connected.
```

## About This Game

```text
[h2]One-time purchase—no subscription, no account[/h2]
Turn your smart trainer into a native, offline-first cycling game. Buy once on Steam—no monthly fee and no cloud account required to ride.

The game is built on MIT-licensed source as a transparency and community-friendly engineering choice; your purchase supports continued development on Steam.

[h2]Real smart-trainer resistance[/h2]
Penguin Pass reads power and cadence and can drive climb resistance over Bluetooth Low Energy:

[list]
[*] FTMS (Fitness Machine Service)
[*] Garmin / Tacx FE-C
[*] Wahoo legacy trainer control (WCPS)
[*] Zwift trainer service (0xFC82), including 24-speed virtual shifting on Cog / Ride setups
[*] Cycling Power and CSC cadence (read-only when no control point is present)
[*] Heart-rate straps over standard BLE heart-rate service
[/list]

Ridden and confirmed on a Garmin Tacx Neo 2T (power and hill resistance) with real Zwift Play, Click, and Ride controllers. OpenBikeControl remotes over Bluetooth and the local network are in the game (Settings → OpenBikeControl, default off); a first hardware ride of that path is still pending. Other trainers in the supported protocol families are implemented and waiting on more real-world reports—share hardware feedback and BLE traces in the Steam Community Hub & Discussions.

[h2]Built-in courses (+ reverse)[/h2]
[list]
[*] [b]Penguin Pass[/b] — 16.5 km alpine flagship climb-and-descent loop
[*] [b]Millbrook Crossing[/b] — 6 km alpine village and lake Figure-8
[*] [b]Redrock Caldera[/b] — 9.5 km desert Figure-8 oasis circuit
[*] [b]Lonely Road[/b] — 18 km solitary farmland highway (no bots)
[*] [b]Welcome to the Jungle[/b] — 12 km tropical karst river valley
[*] [b]Tuning Loop[/b] — 2 km true-flat loop for steady training and hardware checks (no bots, arcade off)
[*] [b]Endless Road[/b] — unbounded seed-stable rolling road with no finish line
[*] [b]Gravel trails[/b] — Rolling gravel 10 km, Desert gravel 10 km
[*] [b]Paved generated routes[/b] — Rolling 5 / 10 / 20 km, Mountain 10 km, Desert 10 / 20 km, Flat 10 km (rerollable seeds)
[/list]

Every loop course can be ridden forward or in reverse (separate personal bests and ghosts). Drop custom JSON routes into the [code]routes/[/code] folder beside your settings to add more roads.

Along the road: dynamic time of day (dawn, day, sunset, night with bike headlight), live weather (clear, cloudy, rain, snow or desert dust, fog), computer pace riders and drafting, timed sprint and climb segments, personal-best ghosts, lane fish and powerups (Feather, Aero, Burst), and the rider picks from a set of kits, with one more kit earned by climbing.

[h2]Structured workouts + .zwo import[/h2]
Built-in plans from easy spins through sweet spot, threshold, VO₂-style intervals, sprints, and an FTP ramp test—with ERG target control, live ±25% difficulty bias, and training-load stats (TSS, IF, kJ).

Drop custom Zwift [code].zwo[/code] files into the [code]workouts[/code] folder beside your saved settings.

[h2]Physiology, heart-rate zones, and trends[/h2]
Track a lifetime 5 s to 60 min peak power curve, Critical Power and W′, and personalized high-intensity intervals from your curve. Live heart rate is coloured by personal LTHR, Karvonen HRR, or auto-observed max-HR zones. The Trends screen charts recent rides with average power, TSS load, and aerobic efficiency (EF).

[h2]Ride together (multiplayer)[/h2]
Ride solo or share a course with up to sixteen riders:

[list]
[*] Steam lobbies, friend invites, and an in-game open-ride list (Steam build; live Steam lobby testing still in progress)
[*] LAN discovery (mDNS) and direct UDP when Steam is not running (verified headless on one machine; real LAN between two PCs not yet confirmed)
[*] Shared draft, pause roster, and race results
[/list]

[h2]Ride your way[/h2]
[list]
[*] Each ride saves as an offline [code].fit[/code] activity file
[*] Optional Strava upload with your own API keys (a real ride FIT has been uploaded)
[*] Built-in LAN companion dashboard—open live metrics in a phone or tablet browser on the same Wi-Fi; no extra app to install (used from a phone on the LAN)
[*] Zwift Play / Click / Ride controller support for lanes, power, and menus
[*] OpenBikeControl remotes over Bluetooth and the local network (Settings → OpenBikeControl, default off). BikeControl can bridge Di2, AXS, and Zwift remotes onto that path. A first hardware ride of this path is still pending.
[*] Full keyboard, gamepad, and Steam Deck controls; chase, handlebar, drone, and helicopter cameras
[/list]

Without a trainer, Up and Down (or triggers) step simulated power in 25 W increments.

[h2]Community and hardware feedback[/h2]
Early Access riders help harden Bluetooth pairing across trainers, heart-rate straps, and controllers. Post traces, pairing notes, and platform reports in Steam Community Hub & Discussions—we read them when prioritizing fixes and protocol coverage.
```

## Early Access Questionnaire

Ready-to-paste answers for Steamworks Early Access fields (no external links; no fixed release dates).

```text
Why Early Access?
Penguin Pass already rides on real hardware—hill resistance and power on a Tacx Neo 2T, a real ERG workout on that trainer, a Garmin HRM600 strap with heart rate on the Strava upload, Zwift controllers, the LAN companion dashboard from a phone, a Windows build on a physical desktop, structured workouts, multiplayer plumbing, and offline FIT recording—but many trainer brands, OpenBikeControl remotes, Steam lobbies, and a macOS build on a real Mac still need confirmation on riders' setups. Early Access lets paying players use the full game while we close those gaps with real-world feedback instead of shipping blind.

Approximately how long will this game be in Early Access?
We expect Early Access to run until core trainer and controller pairing is dependable across the protocol list, Steam Ride Together is reliable for typical home setups, and the macOS build is exercised on a real Mac—not a fixed calendar date. Progress follows community reports and milestone updates, without promising a day-one launch for 1.0.

How is the full version planned to differ from the Early Access version?
1.0 aims for broader hardware confidence (more FTMS, FE-C, Wahoo, and Zwift-trainer families confirmed on real rides), finished Steam lobby and invite flow, heart-rate validated on common setups, and polished audio, UI, and performance. Standing-start trace on the Neo 2T is captured and drove **0.5 m/s** low-speed floor plus Tacx cadence merge; rider confirmed launch feel on the bike by feel (no new trace for that step). Virtual-road HUD and FIT stay on game physics; CSC **2.105 m** stays diagnostic. ERG on the Neo 2T and the LAN companion dashboard from a phone are already confirmed in Early Access. Planned content growth includes endless-route streaming improvements, optional TV streaming features, and more landmarks and art where CC0 assets fit.

What is the current state of the Early Access version?
Playable end-to-end: built-in courses (plus reverse and Endless Road), structured workouts with ERG and .zwo import, pace riders and drafting, fish and powerups, segments and ghosts, time of day and weather, offline FIT saves, optional Strava keys, LAN companion dashboard, Ride Together over direct UDP and LAN discovery, Steam multiplayer hooks in Steam builds, and OpenBikeControl remotes over Bluetooth and the local network (setting default off). Confirmed on a Tacx Neo 2T for power, grade, and a real ERG workout; Zwift controllers confirmed; LAN companion dashboard used from a phone on the LAN; Windows zip run on a physical desktop. A real ride FIT has been uploaded to Strava, including heart rate from a Garmin HRM600. Still pending or partial: a first OpenBikeControl hardware ride, ride together between two machines on a real network, Steam lobbies against live Steam accounts, and macOS on a physical Mac.

Will the game be priced differently during and after Early Access?
Early Access launches at $4.99 USD. We plan to move the 1.0 store price toward $9.99 USD when Early Access ends, with advance notice in store news before any increase. Early Access purchasers keep their access; we do not plan to add subscriptions or required accounts.

How are you planning on involving the Community in your development process?
Use Steam Discussions and the Community Hub for trainer pairing results, controller notes, workout and multiplayer bugs, and wishlist features. We prioritize fixes from reproducible BLE traces and clear platform reports. Breaking changes get called out in patch notes. Riders who want deeper engineering conversation can use the MIT source under the shipped licence; store updates and feedback stay on Steam.
```

## Store Tags & Categories

Suggested Steam store tagging (adjust in Steamworks as needed):

| Kind | Values |
| --- | --- |
| **Genre** | Sports, Racing, Simulation, Indie, Early Access |
| **Features** | Early Access, Single-player, Multi-player, Online Co-Op, Partial Controller Support, Full Controller Support, Steam Cloud |
| **Themes** | Cycling |

Categories to enable where applicable: **Sports**, **Simulation**, **Early Access**, **Single-player**, **Multi-player** (Ride Together: Steam lobbies, friend invites, LAN discovery, direct UDP), controller support flags, **Steam Cloud** (settings, records, arcade progress, and `rides/*.fit`—not `strava.toml`; see `docs/steam-release.md`).

**Page notes:** Valve store guidelines do not allow external website URLs in the written description. Do not link to off-Steam free downloads on the store page—direct riders to the Steam Community instead.

## System Requirements

Ship builds for **Linux / SteamOS** (Steam Linux Runtime 4.0), **Windows**, and **macOS** (universal binary). Simulated-rider mode works with no trainer—keyboard or gamepad only.

### Linux / SteamOS — Minimum

| | |
| --- | --- |
| **OS** | SteamOS 3+ or Linux with **Steam Linux Runtime 4.0** |
| **Processor** | 64-bit x86 CPU |
| **Memory** | 4 GB RAM |
| **Graphics** | Vulkan 1.2+ capable GPU |
| **Storage** | ~500 MB available space |
| **Network** | Optional (offline play; Ride Together, LAN dashboard, and Strava need network when used) |
| **Additional** | Optional Bluetooth LE adapter for smart trainers and heart-rate straps |

### Windows — Minimum

| | |
| --- | --- |
| **OS** | Windows 10 or 11 (64-bit) |
| **Processor** | 64-bit x86 CPU |
| **Memory** | 4 GB RAM |
| **Graphics** | Vulkan 1.2+ capable GPU |
| **Storage** | ~500 MB available space |
| **Network** | Optional (offline play; Ride Together, LAN dashboard, and Strava need network when used) |
| **Additional** | Optional Bluetooth LE adapter for smart trainers and heart-rate straps |

### macOS — Minimum

| | |
| --- | --- |
| **OS** | macOS 12 or later (Apple Silicon or Intel; universal binary) |
| **Processor** | 64-bit x86 or Apple Silicon CPU |
| **Memory** | 4 GB RAM |
| **Graphics** | Metal-capable GPU (Vulkan via MoltenVK in the export) |
| **Storage** | ~500 MB available space |
| **Network** | Optional (offline play; Ride Together, LAN dashboard, and Strava need network when used) |
| **Additional** | Optional Bluetooth LE adapter for smart trainers and heart-rate straps |

### Recommended (all platforms)

| | |
| --- | --- |
| **OS** | Current SteamOS, Windows, or macOS with up-to-date GPU drivers |
| **Graphics** | Dedicated or strong integrated GPU; Vulkan 1.2+ on Linux and Windows |
| **Additional** | Smart trainer with FTMS, FE-C, Wahoo control, or Zwift trainer service; BLE heart-rate strap optional |

## Store Asset Checklist Reference

Capsules and library art (generated, Steam-required sizes):

- `packaging/steam/assets/` — header, main, small, vertical, library capsule, library hero, library logo, shortcut icon, app icon
- Source SVGs: `packaging/steam/assets/src/`
- Capsule size table: `docs/steam-assets.md`

**Gameplay trailer:** Ship at least one **1920×1080** gameplay trailer (Steam store video requirements) showing trainer HUD, a course ride, and pairing or workout flow where possible.

Screenshots (1920×1080 for Steam store):

- `docs/img/shots/steam/` — Millbrook peloton, Redrock Caldera, and the workout HUD (1920×1080)
- `docs/img/shots/showcase/` — course ride heroes, title, menus, and coaching
- Additional ride shots: `docs/img/shots/`

## Credits / Notices

| Component | Licence | Where |
| --- | --- | --- |
| Penguin Pass source code | MIT | `LICENSE` (shipped in export as `licenses/LICENSE`) |
| Godot Engine 4.8 | MIT | `licenses/GODOT-LICENSE.txt`, `licenses/GODOT-COPYRIGHT.txt` after `./x fetch` + `./x export` |
| Bundled 3D art, textures, sky, music, SFX | CC0 1.0 (interface font: SIL OFL 1.1) | `docs/assets.md` — full author table |

CC0 art does not require attribution, but the credits table in `docs/assets.md` is the line to paste into the store credits section (Quaternius, Kenney, Poly Haven / ambientCG, OpenGameArt music authors, and sound credits listed there).