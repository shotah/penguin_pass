# Steam store copy (Penguin Pass)

Ready-to-paste sections for Steamworks. Pricing: **Free**. Licence: **MIT** (see `LICENSE`).

<!-- Short description character count: 215 (Steam limit 300) -->

## Short Description (paste block)

```text
Native indoor cycling game for smart trainers. Free & open source (MIT)—no subscription, no account. Ride offline with real hill resistance, structured ERG workouts, and simulated power when no trainer is connected.
```

## About This Game

```text
[h2]Free indoor cycling—no subscription, no account[/h2]
Turn your smart trainer into a native, offline-first cycling game. Penguin Pass is MIT-licensed and free: no monthly fee, no cloud lock-in, and no account required to ride.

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

Ridden and confirmed on a Garmin Tacx Neo 2T (power and hill resistance) with real Zwift Play, Click, and Ride controllers. Other trainers in the families listed in the repo ([code]docs/trainers.md[/code]) are supported via those same protocols—community BLE traces from [code]./x play --trace[/code] help the most.

[h2]Twelve built-in courses (+ reverse)[/h2]
[list]
[*] [b]Penguin Pass[/b] — hand-built 5 km alpine climb and descent loop
[*] [b]Lonely Road[/b] — 18 km solitary farmland highway (no bots)
[*] [b]Endless Road[/b] — unbounded seed-stable rolling road with no finish line
[*] [b]Gravel trails[/b] — Rolling gravel 10 km, Desert gravel 10 km
[*] [b]Paved generated routes[/b] — Rolling 5 / 10 / 20 km, Mountain 10 km, Desert 10 / 20 km, Flat 10 km (rerollable seeds)
[/list]

Every loop course can be ridden forward or in reverse (separate personal bests and ghosts). Drop custom JSON routes into the [code]routes/[/code] folder beside your settings to add more roads.

Along the road: dynamic time of day (dawn, day, sunset, night with bike headlight), live weather (clear, cloudy, rain, snow or desert dust, fog), computer pace riders and drafting, timed sprint and climb segments, personal-best ghosts, lane fish and powerups (Feather, Aero, Burst), and the rider picks from a set of kits, with one more kit earned by climbing.

[h2]15 structured workouts + .zwo import[/h2]
Built-in plans from easy spins through sweet spot, threshold, VO₂-style intervals, sprints, and an FTP ramp test—15 workouts total with ERG target control, live ±25% difficulty bias, and training-load stats (TSS, IF, kJ).

Drop custom Zwift [code].zwo[/code] files into the [code]workouts[/code] folder beside your saved settings (see [code]docs/workouts.md[/code]).

[h2]Ride together (multiplayer)[/h2]
Ride solo or share a course with up to sixteen riders:

[list]
[*] Steam lobbies, friend invites, and an in-game open-ride list (Steam build)
[*] LAN discovery (mDNS) and direct UDP when Steam is not running
[*] Shared draft, pause roster, and race results—see [code]docs/multiplayer.md[/code]
[/list]

[h2]Ride your way[/h2]
[list]
[*] Each ride saves as an offline [code].fit[/code] activity file
[*] Optional Strava upload with your own API keys
[*] Built-in LAN companion dashboard—open live metrics in a phone or tablet browser on the same Wi-Fi; no extra app to install
[*] Zwift Play / Click / Ride controller support for lanes, power, and menus
[*] Full keyboard, gamepad, and Steam Deck controls; chase, handlebar, drone, and helicopter cameras
[/list]

Without a trainer, Up and Down (or triggers) step simulated power in 25 W increments.

[h2]Free & open source—contributors welcome[/h2]
Source, issues, and traces: [url=https://github.com/shotah/penguin_pass]https://github.com/shotah/penguin_pass[/url]

We welcome developers, 3D artists, Windows and macOS testers, and riders with Wahoo KICKR, Zwift Hub / Ride, JetBlack Victory, Elite, Saris, or other FTMS trainers—especially BLE traces from [code]./x scan[/code] and [code]./x play --trace[/code].
```

## Store Tags & Categories

Suggested Steam store tagging (adjust in Steamworks as needed):

| Kind | Values |
| --- | --- |
| **Genre** | Sports, Racing, Simulation, Indie |
| **Features** | Free To Play, Single-player, Multi-player, Online Co-Op, Partial Controller Support, Full Controller Support, Steam Cloud |
| **Themes** | Cycling |

Categories to enable where applicable: **Sports**, **Simulation**, **Free To Play**, **Single-player**, **Multi-player** (Ride Together: Steam lobbies, friend invites, LAN discovery, direct UDP), controller support flags, **Steam Cloud** (settings, records, arcade progress, and `rides/*.fit`—not `strava.toml`; see `docs/steam-release.md`).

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

Screenshots (1920×1080 for Steam store):

- `docs/img/shots/steam/` — title, alpine peloton, workout HUD, and other 1080p shots
- Additional ride shots: `docs/img/shots/`

## Credits / Notices

| Component | Licence | Where |
| --- | --- | --- |
| Penguin Pass source code | MIT | `LICENSE` (shipped in export as `licenses/LICENSE`) |
| Godot Engine 4.7.2 | MIT | `licenses/GODOT-LICENSE.txt`, `licenses/GODOT-COPYRIGHT.txt` after `./x fetch` + `./x export` |
| Bundled 3D art, textures, sky, music, SFX | CC0 1.0 (interface font: SIL OFL 1.1) | `docs/assets.md` — full author table |

CC0 art does not require attribution, but the credits table in `docs/assets.md` is the line to paste into the store credits section (Quaternius, Kenney, Poly Haven / ambientCG, OpenGameArt music authors, and sound credits listed there).