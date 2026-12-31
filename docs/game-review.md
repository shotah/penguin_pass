# Game review

Harsh product review of Penguin Pass, captured for polish. This is a
punch list of holes, with the evidence that produced them. Topic docs
remain the source of truth for how a system is supposed to work.
Actionable todos, split by agent lane, live in
[game-review-work.md](game-review-work.md).

Judge the product as a trainer. The rider should be able to sweat,
hold a workout, and put down honest kilometres. The world has to play
well enough for that hour. Simulation is for tests and development.

**Date:** 26 December 2026
**Build:** local debug library on this Steam Deck, plus checked-in
showcase, Steam, atmosphere, and UI mockup pictures.
**Play session:** windowed scratch launch with `--no-bluetooth`,
`--fake-trainer`, a throwaway settings file, music and sound off.
Courses ridden or opened: Penguin Pass title, Endless Road, Lonely
Road, Welcome to the Jungle.
**Out of scope:** riding other trainer brands. Hardware breadth is
listed as a shipping risk.

Visual judgement used Grok 4.7 after Gemini was unavailable. Live play
confirmed several shot findings and retired one stale marketing bug:
the checked-in Settings shot still clips a Ghost row; the live Settings
screen now uses grouped sections and did not clip that row.

## Verdict

Penguin Pass is a real indoor trainer with a readable console,
structured workouts, FIT and Strava plumbing, and a few dressed
streets. As a paid Zwift or MyWhoosh alternative it is still a
prototype wearing store-page adjectives. The ride numbers work. Almost
everything a rider stares at for an hour does not.

The engineering docs are honest. The README is oversold. Millbrook
Market Square and the companion dashboard look finished. The rest of
the world is empty lawn, paper mountains, blob trees, and a mannequin
on a bike. The HUD is a cockpit. Multiplayer, Steam, macOS, Deck Game
Mode, and most of the trainer matrix are still unverified. The product
is for riding a trainer. Keyboard simulation is a test and development
path, and those rides stay unsaved on purpose.

That is Early Access software. It is not a store page yet.

## What already works

Keep these while polishing the holes:

- Bottom console hero numbers: power, cadence, speed, grade.
- Structured workouts, ERG, `.zwo` import, 4-week plans.
- Neo 2T power, hill resistance, ERG, FIT, and a real Strava upload on
  this setup.
- Companion dashboard: large numbers, course profile, next-kilometre
  chart.
- Cast discovery on this LAN found the Nest hubs and the Bravia.
- Millbrook Market Square is a place a rider can name.
- Course picker now has a Random closed loop card, Endless Road, and
  Direction.
- Pause copy admits the ride keeps going underneath.

## How this review was gathered

1. Live play of menus, course picker, title, ride HUD, pause, Settings,
   summary, and Cast.
2. Inspection of `docs/img/shots/`, `docs/img/world/atmosphere/`, and
   `docs/img/ui/` mockups.
3. Cross-check against README, roadmap, and topic docs for unverified
   claims.

Checked-in showcase shots lag the live UI. Title rows are now grouped
(`Rider`, `Ride together`, `Stats`). Settings is sectioned. The picker
list is shorter than the old preset dump. Judge the live game, then
refresh the marketing pictures.

## First ten minutes

The title screen is a long list over a 3D view that still sells the
world badly. Pairing is buried: **Trainer** and **Heart rate** sit
under **Rider**. A new player can hit **Start ride** and never see a
scan.

With no trainer, the game uses the keyboard rider. That path is for
testing and development. Cadence locks at 85 rpm whenever power is
above zero. The summary then says **Not saved: virtual trainer**.
Progress, FIT, records, and Strava stay empty unless a developer
passes `--track-simulated`. That save gate is intentional: this game
is for riding.

If Bluetooth is expected and a trainer id is already saved, **Start**
and **Ride again** wait for the link. A rider whose trainer never
appears needs pairing or retry, not a nudge onto the keyboard rider.

Course changes hitch. On this session:

| Course | Load |
| --- | --- |
| Endless Road | 2.6 s |
| Welcome to the Jungle | 4.3 s |
| Lonely Road | 23.6 s, almost all of it upload |

During the Lonely Road wait the title still said **Endless Road** and
the footer sat on **Loading Lonely Road (92%)** after the log had
already finished the swap.

The picker truncates **Welcome to the Ju...**. Course blurbs clip at
the bottom of the pane. The map is a thin uncoloured line. Elevation is
a row of stubby bars. The mockup had a grade-coloured route, a real
profile, a start mark, and distance / ascent / steepest. The live
picker is a list with a doodle.

There is no first-run pairing wizard.

## The ride

`docs/ui.md` says the ride is the picture and the HUD stays under about
20% of the frame. The live ride ignores that.

On a jungle ride the frame stacked:

- Simulated rider chip
- Menu prompt
- Segment banner
- Minimap, still the draft widget
- Tall Riders card
- Control-hint chips sitting on the road
- Fish counter
- Full-width elevation strip
- Bottom console

Hero numbers read from the saddle. Secondary type does not: W′ percent,
rider gaps, minimap ticks, zone captions. The minimap is a dark stamp.
On a Figure-8 it still does not answer “where am I?” at a glance.
Landmark diamonds are still open. The minimap has not had a visual
restyle or shot judgement.

The drone / high camera loses the rider. In one jungle shot the bike
was a speck at the bottom of a canopy frame. For an indoor trainer,
losing the rider is a failed camera.

Pause is labelled **Paused** and then says **The ride keeps going
underneath.** There is no coast auto-pause.

Arcade is on by default. Fish and powerups change mass and drag.
Tuning Loop turns them off because they corrupt a serious test. Segment
bests ridden under a powerup are shown and then discarded. A training
ride should be able to keep arcade off and still feel complete.

Pace bots exist. Lonely Road and Tuning Loop correctly drop them. Draft
is the only interaction. Nobody collides. The peloton is a pace line.

This session’s log showed `hawk.ogg` optional-missing, and repeated
`Invalid polygon data, triangulation failed` errors once the ride HUD
came up. Heart rate sat on **Scanning** even with Bluetooth disabled.

Trainer difficulty defaults to 50%, so the legs feel half the HUD
grade. Anyone comparing the screen to the trainer will notice.

## World and courses

The catalog is thin and uneven.

**Millbrook Crossing** is the only loop that feels like a place. Town
Hall, square, lamps, church. Even there the lawns are empty, cobbles
tile loudly, spectators are mannequins, and a fish icon sits on the
road.

**Penguin Pass** is snow plus a box tunnel plus Mount Penguin. The snow
reads as a white sheet. The gallery is a concrete box. The flagship
looks cheap next to its own course notes.

**Redrock Caldera** has an arch and a desert street. Mesas and the arch
wear horizontal stripes. Sand is empty. The volcano is a distant cone.

**Lonely Road** on the title screen was a tan empty field, dead trees,
and a flat horizon. The showcase shot with wheat is kinder than the
live title view. The load time alone would make a rider bounce.

**Welcome to the Jungle** is marketed and still marked unfinished in
`docs/courses/jungle-kit.md` and `docs/world-building.md`. Live, it has a start
gate, palms, and karst blobs. Ground is still a green sheet. Trees are
simple. The concept painting is a different game: dense canopy, carved
ruin, river, dirt shoulders. Docs still say finishing and visual review
remain. There is no jungle shot in the README showcase set.

**Gravel** is alpine countryside with the town deleted.

**Endless Road** is the weakest ride. Docs already say it has no
landmarks, climb cues, or horizon, and it stays alpine. The live title
was murky pines, grey rocks, no backdrop, `0.0 km · 0 m ascent`.
Ride-together refuses Endless entirely.

**Tuning Loop** is a 2 km hardware oval. Useful. Not a reason to buy
the game.

Shared kit shows through after two loops: same trees, same mountain
recipe, same empty ground, same rider, same HUD. Identity is landmark
stickers on one engine look.

Weather is a sky filter. Rain is white streaks on dry cobbles. Snow
keeps a dry brick road and, in the atmosphere set, a rainbow during
snowfall. Fog is grey soup. Dawn is mud. Night is a postcard that fails
as a ride: `moon-night.png` loses the rider outside a headlight puddle.
README language about volumetric clouds, cratered moon, and double
rainbows oversells the stills.

Ground fill, mountain silhouettes, tree kits, rock materials, and night
readability are the Zwift gap. Until those move, more courses will look
like palette swaps.

Art concepts and Steam capsules are cleaner than the live game. Gameplay
shots used as marketing still show **Simulated rider** and the full
debug HUD.

## Rider, menus, coaching

Close-up, Nils is a mannequin: pale face, tube arms, mitt hands. Chase
silhouette works. The bike is cleaner than the body. Rider & bike
stages the preview on a cobble / asphalt seam. Unlockable penguin,
goblin, and yeti cast is still a plan.

Menus are competent and unfinished. Live Settings has grouped sections.
Trends still clips the last summary row in the checked-in shot. Metrics
is a sparse list with no peak-power curve, despite the coaching pitch.
Workout rows use postage-stamp interval bars. Progress bars read as
loading meters. Summary **Fish** rows clip. Summary **Laps** reads `1`
after a short unfinished ride, which matches the HUD lap counter and
still reads like a completed lap.

Coaching has real pieces: CP / W′, peak numbers, HR zones, 4-week
plans, W′ on the console, Trends. `docs/coaching.md` still lists Phase
2 and Phase 3 as future while some of that already ships. There is no
**Today’s workout** title row. After a short unsaved keyboard ride the
summary offered **Use 226 W as FTP**. Suggesting FTP from a virtual
ride that was not even recorded is reckless.

Real calorie counting is missing. Watts and rider weight are on the
ride, and average power already integrates work, but the free-ride
summary never shows kcal or kJ. Workout rows show planned kJ only.

Heart rate is live on the HUD when a strap is paired, and the session
computes average and max HR for FIT. The live summary list does not
show those totals. Min HR is not tracked. FTP is not adjusted from
heart rate. Age is not used, and `220 − age` stays the wrong default.
Zones come from LTHR, Karvonen, or measured max HR when those anchors
exist.

Sim cadence is fake. Keyboard power steps by 25 W. That is enough for
testing and development. It is not a player ride.

Strava needs the player to create an API app, which needs a Strava
subscription, then paste client id and secret. Auto-upload defaults on
after connect. That is a hobbyist flow.

FIT files from the Tuning Loop work recorded `0 m` altitude, `0`
ascent, and placeholder GPS. Strava still accepts them as Virtual
Rides. The file itself does not carry the climb the HUD just showed.

Companion dashboard is the quality bar the 3D game should envy. It
listens on the LAN by default. Fine for a phone on the same Wi-Fi;
surprising on a shared network. Cast still wants FFmpeg, and HLS delay
is a manual offset.

Display name lives in `settings.toml` only. Blank shows as **Rider**.

## Multiplayer, platforms, shipping

Ride-together is a room for a small group on one closed course.
Verified with two headless copies on one machine. Not verified on two
machines, real LAN discovery, or Steam. Steam lobbies have never run
against a live client. Flatpak cannot use Steam. Direct UDP is
unencrypted. Positions are self-reported. No chat. No late join
mid-lap. Endless is refused. Internet play without Steam, VPN, or a
typed address is not a product yet. The Godot invite handler invites
the first friend in the list.

README still says two-machine riding has not been verified. Store copy
still omits Millbrook Crossing, Redrock Caldera, Welcome to the Jungle,
and Tuning Loop. macOS has not been run on a real Mac and is not
notarized. Windows Bluetooth and gamepads are unverified. Deck Game
Mode, Steam Linux Runtime BLE, and Deck 800p frame rate are unverified.
Flatpak Bluetooth is untried, and the bundle has not been installed on
a machine. OpenBikeControl is default off and has no first hardware
ride. Zwift Cog shifting is unconfirmed on a bike. Click v2 is partial
and needs an unlock from the Zwift app first. First-connect BlueZ
pairing dialogs are untried.

Coach voice still needs Steam’s pre-generated AI disclosure before a
store build that ships those clips.

Those are shipping holes. They do not require a drawer of trainers to
see. They do mean Early Access buyers will be the test lab.

## Product holes versus commercial indoor cycling

These are absences:

- ANT+ (Bluetooth only; ANT+ straps never appear)
- Global events, clubs, chat, leaderboards
- Persistent world / drop-in rides
- In-game route editor (custom JSON in a folder)
- Arbitrary generated distance in the picker (`docs/roadmap.md` still
  lists this as open; the live picker has a Random closed loop card
  with steppers, so re-check the roadmap against the game)
- Wheel circumference setting (CSC uses a default; docs say no Settings
  UI)
- Real calorie counting on the ride summary and in the FIT file
- Ride-summary average and max heart rate, plus HR as an effort record
  for the course
- Internet join codes for non-Steam riders
- A first-run pairing wizard

## Ranked polish list

The todos for this list are in [game-review-work.md](game-review-work.md).

1. **Make the world look like a place.** Fill ground, replace paper
   mountains and blob trees, fix striped rock and sheet snow. Millbrook
   streets cannot carry the whole game.
2. **Finish Welcome to the Jungle** and stop marketing it as a peer of
   Millbrook until the live ride matches the kit brief.
3. **Cut HUD clutter** back toward the mockup. Restyle the minimap.
   Hide control chips after the first minute. Shrink the Riders card.
4. **Make night and weather rideable.** Light the road and rider. Wet
   the cobbles. Put snow on the road. Drop the rainbow-in-a-snowstorm
   bug.
5. **Rebuild the rider mesh** and keep the rider visible in every
   camera.
6. **Fix course load and picker.** Lonely Road’s long hitch, stuck
   loading footer, truncated names, clipped blurbs, grade-coloured map,
   real elevation profile.
7. **Fix first-run.** Put Trainer on the title. Do not offer FTP from
   an unsaved keyboard session. Stop HR **Scanning** when Bluetooth is
   off. Recover to pairing when a remembered trainer never appears.
   Leave virtual rides unsaved; simulation is for testing and
   development.
8. **Repair summary and menu clipping** and add the peak-power curve
   Metrics already promises. Show ride kcal, and avg / max heart rate
   when a strap was on.
9. **Verify two-machine LAN ride-together** before selling multiplayer.
   Steam lobbies after a live client exists.
10. **Refresh store shots and copy.** Current marketing frames still
    say Simulated rider, keep the full debug HUD, and omit shipped
    courses.

## Shot notes

Specific pictures that currently undersell or contradict the pitch:

| Shot | Problem |
| --- | --- |
| `docs/img/shots/showcase/title.png` | Stale title list; empty lawn staging |
| `docs/img/shots/showcase/settings.png` | Ghost row clipped; live Settings has moved on |
| `docs/img/shots/showcase/course-picker.png` | Thin map, stubby elevation, old preset list |
| `docs/img/shots/showcase/coaching-trends.png` | Last summary row clipped |
| `docs/img/shots/showcase/coaching-metrics.png` | No peak-power curve |
| `docs/img/shots/showcase/workout-picker.png` | Interval bars too small to read from the saddle |
| `docs/img/shots/showcase/millbrook-ride.png` | HUD clutter, fish on the road, hint chips |
| `docs/img/shots/showcase/penguin-pass-ride.png` | White snow sheet, box gallery, paper peaks |
| `docs/img/shots/showcase/desert-ride.png` | Striped mesas and arch, empty sand |
| `docs/img/shots/showcase/lonely-road-ride.png` | Instanced wheat; live title was barer |
| `docs/img/shots/showcase/gravel-ride.png` | Millbrook countryside with the town deleted |
| `docs/img/shots/showcase/rider-bike.png` | Mannequin close-up, cobble seam under the bike |
| `docs/img/shots/steam/alpine-peloton-1080.png` | Simulated rider, full HUD, mannequin spectators |
| `docs/img/world/atmosphere/alpine-rain.png` | Rain streaks, dry cobbles |
| `docs/img/world/atmosphere/alpine-snow.png` | Dry road, rainbow during snow |
| `docs/img/world/atmosphere/moon-night.png` | Rider and road lost outside the headlight |
| `docs/img/world/atmosphere/alpine-dawn.png` | Muddy grade, peaks lose form |
| `docs/img/art/concept-jungle-day.jpg` | Concept density the live jungle does not match |
| `docs/img/ui/hud-steady.png` | Mockup HUD budget the live ride does not keep |
| `docs/img/ui/course-picker.png` | Mockup map and profile the live picker does not keep |
| `docs/img/shots/showcase/companion-dashboard.png` | Quality bar the 3D HUD should envy |

Live jungle ride notes from this session: start gate reads; canopy is
still sparse; karst peaks are grey blobs; drone camera loses the rider;
control chips sit on the road; minimap is a thin line.

## Sound

This play session muted music and sound, so ears did not judge the mix.
`docs/sound.md` still says the first ride has nothing from the chain.
The live log from this session printed `drivetrain` mix lines, so
re-listen before treating that sentence as current. `hawk.ogg` was
optional-missing. Coast clicks may not read as a freehub. Rider
breathing defaults off. A real ride on 26 December 2026 reported music,
breathing, and crowds as clear; wind and coasting were not an isolation
pass.

## What this review did not do

- Ride a real trainer in this session. Keyboard play was a development
  stand-in, not the product path.
- Listen to the mix
- Two-machine LAN or Steam
- macOS, Windows Bluetooth, Deck Game Mode
- Flatpak install
- OpenBikeControl hardware
- Inspect motion for z-fighting or animation pops

## Related docs

- [roadmap.md](roadmap.md) — Early Access and 1.0 gates
- [ui.md](ui.md) — HUD budget and mockups
- [minimap.md](minimap.md) — draft map, remaining visual closeout
- [world-building.md](world-building.md) — Endless and jungle gaps
- [jungle-kit.md](courses/jungle-kit.md) — Welcome to the Jungle finishing still open
- [multiplayer.md](multiplayer.md) — verified vs not verified
- [steam-store-copy.md](steam-store-copy.md) — store claims
- [coaching.md](coaching.md) — physiology, plans, remaining cue work
- [speed-and-distance.md](speed-and-distance.md) — FIT and odometer gaps
- [game-review-work.md](game-review-work.md) — todos split by agent lane
- [sound.md](sound.md) — mix listen notes
