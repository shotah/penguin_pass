# Roadmap

This page works backward from **1.0**. Player-facing status is in
[README.md](../README.md). Steamworks steps stay in
[steam-release.md](steam-release.md). Course geometry stays in
[course.md](course.md).

## What 1.0 means

**1.0** is the full product after Early Access, with a planned store price
toward **$9.99 USD**. **Early Access** is **$4.99 USD** and is the same
playable game, sold while remaining hardware and Steam checks close.

**1.0** is done when all of these are true:

- A rider can pair a smart trainer over the shipped BLE protocols and ride
  with hill resistance. The Tacx Neo 2T / Garmin HRM600 / Zwift controller
  setup is already confirmed; **1.0** wants dependable pairing across the
  protocol families from real reports.
- Built-in showcase loops, reverse, generated routes, gravel trails, and
  Endless Road are the course catalog.
- Workouts, ERG, FIT, optional Strava, HUD, and the ride mix work as they
  do now.
- Ride together works on a real LAN between two machines, and Steam
  lobbies and invites work against two real Steam accounts.
- Linux / Steam Deck, Windows, and macOS builds have been run on real
  machines (Windows already has; macOS has not).
- Steam store, Cloud, Deck Game Mode ride, and Deck compatibility review
  are done.

**Not required for 1.0:** ANT+, Flathub, Synthwave course, extra music or
vibe work, more landmarks, organic v2 generator, Steam leaderboards.

## Work backward

### Now: Early Access launch

Open Steam items only. Details and ordering are in
[steam-release.md](steam-release.md) and
[steam-store-copy.md](steam-store-copy.md).

Partner review, the **$100** fee, the App ID, the Coming Soon page, and
the Early Access questionnaire are done. The remaining wait is Valve's
45-day hold and validation.

- Store page, capsules, 1920×1080 shots, gameplay trailer
- Refresh store copy: the built-in list must include Millbrook Crossing,
  Redrock Caldera, Welcome to the Jungle, and Tuning Loop (store copy
  currently omits those)
- `STEAM=1` depots, beta then default after Deck install
- Steam Cloud
- First Steam Game Mode ride with a real trainer
- Deck compatibility review
- Paid Early Access launch

### Then: Early Access to 1.0

- Two-machine LAN ride together
- Live Steam lobbies
- macOS on a real Mac
- Broader trainer and heart-rate reports
- OpenBikeControl first hardware ride (in the game, default off; see
  [openbikecontrol-implementation.md](openbikecontrol-implementation.md))

### Courses

Shipped built-in loops and their roles:

| Course | Role |
| --- | --- |
| Penguin Pass | 16.5 km alpine flagship |
| Millbrook Crossing | 6.0 km alpine village Figure-8 |
| Redrock Caldera | 9.5 km desert Figure-8 |
| Lonely Road | 18 km solitary farmland, no bots |
| Welcome to the Jungle | 12 km tropical karst |
| Tuning Loop | 2 km true-flat hardware and training loop, no bots, arcade off |

Plus generated paved presets, gravel trails, Endless Road, reverse, and
custom routes under `user://routes/` ([course.md](course.md)).

**Open course work:** refresh Steam store copy so the built-in list matches
the shipped catalog. Let riders pick an arbitrary distance for finite
generated routes—the course picker still lists fixed-distance presets and
rerolls the seed (Endless Road already streams; closed built-in loops still
bake at load).

**Later course ideas** (Synthwave hidden course, organic v2 picker mode, and
similar) stay under [Later](#later).

## Already in the game

The ride is end-to-end today: BLE smart trainers and heart-rate straps,
Zwift controllers and OpenBikeControl remotes (default off), structured
workouts with ERG and `.zwo` import, offline FIT recording and optional
Strava, the LAN companion dashboard, Google Cast, corner minimap, pace
riders and drafting, fish and powerups, segments and ghosts, time of day
and weather, coaching trends, and ride-together plumbing on direct UDP. A
Neo 2T ride, mix listen, hardware traces, and Cast to TV are confirmed
on this setup. The rider uses Cast actively.
This section is not a milestone log; see README and the topic docs for depth.

## Later

- ANT+ radios (Bluetooth is what ships today)
- Flathub listing ([flatpak.md](flatpak.md))
- Outrun Light-Cycle bike and a hidden Synthwave course
  ([rider-direction.md](rider-direction.md))
- Unlock badges tied to summit, sprint, and course milestones
- Organic (v2) generator as an opt-in course-picker mode
- Optional Steam leaderboards and friend ghosts
  ([multiplayer.md](multiplayer.md))
- More bundled music and a stronger ride vibe