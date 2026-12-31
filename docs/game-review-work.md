# Game review work

Actionable todos from [game-review.md](game-review.md). The review stays
the critique. This page is the work plan.

Penguin Pass is a real indoor workout. Prefer slices that help a rider
pair a trainer, hold the effort, see the road, and keep an honest
record. Keyboard and fake-trainer paths stay on the test bench.

One slice per worker. Two slices that touch the same file run one after
the other. A slice is done only after the matching doc is updated and
the crate checks in `AGENTS.md` pass.

## Agent lanes

| Lane | Who | When |
| --- | --- | --- |
| **Code now** | `composer-2.5-fast` for a small mechanical Rust, JSON, or test slice. `grok-4.7-xhigh` for a larger coding or investigation slice. | Ready. Gemini tokens are out. |
| **Look later** | `gemini-4-neon-high` owns UI look, images, and 3D. | Parked until Gemini tokens return. While Gemini is unavailable, `grok-4.7-xhigh` may take a look slice only if the owner assigns it. |
| **Owner** | A person on hardware, a second machine, or a store form. | Needs a ride, a listen, or a second device. |
| **Later** | Product ideas the review named. | After Early Access polish. |

Mechanical wiring that reuses layout numbers and strings the docs
already own stays on a coding agent. Restyle, mesh, terrain look,
weather look, rider look, and shot judgement stay on the look lane.

## Code now

These slices do not need a new look. They fix bugs, copy, state, and
docs.

### Load and picker

- [x] **C1. Course-load footer and title label.** After a pick, the
  title kept the old course name and sat on `Loading Lonely Road (92%)`
  after the log had already finished the swap. Files:
  `crates/pp-godot/src/game/course.rs`, title chrome in
  `crates/pp-godot/src/game/shell/`, `docs/game.md`. Done when the
  footer and the Course row match the loaded course on the same frame
  the swap finishes.
- [x] **C2. Lonely Road upload hitch.** That load took about 24 s, almost
  all of it upload. Find why Lonely Road upload dwarfs Jungle and
  Endless, then cut the hitch or show honest progress. Files:
  `crates/pp-godot/src/world/loader.rs`, `docs/game.md`,
  `docs/world-building.md`. Done when a Lonely Road pick no longer
  stalls the title for that long, or the remaining wait is explained
  in the footer with a moving percent.
- [x] **C3. Picker name overflow.** The live picker showed
  `Welcome to the Ju...`. Keep the full built-in name on the existing
  row. Files: course picker rows in `crates/pp-view/src/shell/`, paint
  in `crates/pp-godot/src/screens/`. Done when every built-in name
  reads in full at 1280×800.
- [x] **C4. Picker blurb clip.** Course notes clip at the bottom of the
  detail pane. Files: same picker paint path, `docs/ui.md`. Done when
  the Lonely Road and Jungle blurbs can be read to the last sentence,
  by wrap or scroll, without a look restyle.

### First run and recording

- [x] **C5. Trainer on the title.** Pairing is buried under **Rider**.
  Put **Trainer** and **Heart rate** back on the title using the
  existing title row. Files: `crates/pp-view/src/shell/`,
  `docs/ui.md`, `docs/session.md`. Done when a new player can open
  pairing from the first screen.
- [x] **C6. Virtual-ride save copy.** Closed as intentional. Penguin
  Pass is for riding a trainer. Keyboard / fake-trainer simulation is
  for testing and development. Unsaved virtual rides stay unsaved.
  Do not add a player settings toggle or a “keep this demo ride” path.
  `--track-simulated` stays a developer flag.
- [x] **C7. No FTP prompt on an unsaved virtual ride.** A short keyboard
  ride offered `Use 226 W as FTP`. Skip the prompt when the ride was
  not saved. Files: `crates/pp-session/src/coach.rs`,
  `crates/pp-session/src/session_play.rs`, summary in `pp-view`,
  `docs/coaching.md`. Done when a virtual unsaved ride never offers an
  FTP write.
- [x] **C8. Heart-rate Scanning with Bluetooth off.** Settings showed
  **Scanning** under `--no-bluetooth`. Show **Off** or **Bluetooth
  unavailable**. Files: `crates/pp-session/src/heart.rs`, Settings
  strings, `docs/session.md`. Done when a no-Bluetooth launch does not
  claim a scan.
- [x] **C9. Remembered trainer never appears.** **Start** waits on a
  saved trainer id with no clear recovery. After a timeout, send the
  rider to pairing or a retry. Do not steer them onto the simulated
  rider; that path is for testing and development. Files: session link
  / title start gate, `docs/session.md`. Done when a missing remembered
  trainer cannot pin the rider on the title.

### Menus, HUD bugs, assets

- [x] **C10. Summary and Trends overflow.** Summary **Fish** clipped.
  The checked-in Trends shot clips the last summary row. Fix overflow
  on the existing panels. Files: summary and Trends paint,
  `docs/ui.md`. Done when those rows are fully visible at 1280×800.
- [x] **C11. Summary Laps label.** A short unfinished ride still prints
  `Laps 1`, which reads as a finished lap. Rename to the current lap
  or print completed laps. Files: summary strings, `docs/ui.md`,
  `docs/session.md`. Done when the summary cannot be read as a
  completed lap the rider did not finish.
- [x] **C12. Display name row.** Ride-together still shows `Rider`
  until `display_name` is edited in `settings.toml`. Add a Settings
  row that reuses the existing 48 px row. Files: `crates/pp-view/src/menu/`,
  `docs/session.md`, `docs/multiplayer.md`. Done when a rider can set
  the name other riders see without opening the file.
- [x] **C13. Ride HUD polygon errors.** The play log filled with
  `Invalid polygon data, triangulation failed` once the ride HUD came
  up. Find the bad polygon, likely minimap or elevation strip, and
  stop the error. Files: `crates/pp-godot/src/hud/`,
  `crates/pp-godot/src/hud_minimap.rs`. Done when a short ride logs
  none of those errors.
- [x] **C14. Missing `hawk.ogg`.** Launch logged
  `PENGUIN_PASS_SOUND optional-missing hawk.ogg`. Either ship the clip
  with licence rows in `docs/assets.md`, or stop requesting a missing
  optional file. Files: sound load path, `docs/sound.md`,
  `docs/assets.md`.
- [x] **C15. Hide control-hint chips after the first minute.** Keep the
  current chip look. Drop the chips after the rider has moved, or
  after a short ride timer. Files: HUD present path, `docs/ui.md`.
  Done when a ride past the first minute no longer paints the hint
  chips on the road. Restyle stays on the look lane.

### Docs and store text

- [x] **C16. Coaching doc versus shipped cues.** `docs/coaching.md`
  still lists Phase 2 and Phase 3 as future while plans, W′, and the
  FTP summary prompt already ship. Mark what is live. Add a
  **Today’s workout** title row only if the owner wants that cue now;
  otherwise record it as still open.
- [x] **C17. Roadmap generated-distance claim.** `docs/roadmap.md` still
  says the picker lists fixed-distance presets. The live picker has a
  **Random closed loop** card with steppers. Re-read the picker and
  correct the roadmap.
- [x] **C18. Store copy course list.** `docs/steam-store-copy.md` still
  omits Millbrook Crossing, Redrock Caldera, Welcome to the Jungle,
  and Tuning Loop. Update the built-in list. No capsule art in this
  slice.
- [x] **C19. Sound doc versus drivetrain.** `docs/sound.md` still says
  the first ride has nothing from the chain. The play log printed
  `drivetrain` mix lines. Re-read the code, then correct the doc. A
  listen stays on the owner lane.
- [x] **C20. FIT altitude and ascent.** Tuning Loop notes recorded
  `0 m` altitude, `0` ascent, and placeholder GPS. Write course
  altitude and ascent into the FIT when the path has them. Files:
  `crates/pp-record`, `docs/recording.md`,
  `docs/speed-and-distance.md`. Done when a saved ride file carries
  the climb the HUD showed.
- [x] **C21. Wheel circumference row.** CSC uses a default and docs say
  there is no Settings UI. Add a Settings row that reuses the existing
  48 px row. Files: settings, `docs/speed-and-distance.md`,
  `docs/bluetooth.md`. Done when a rider can set circumference without
  a code change.

### Training totals

- [x] **C22. Real calorie counting is missing.** The ride knows watts
  and rider weight, and `RideStats` already integrates power over time
  for average power. A free-ride summary never shows energy. Workout
  rows show planned kJ only. FIT stores power, not calories. Add live
  ride work from that integral. Show **Energy** on the summary as kcal,
  using the cycling shortcut that 1 kJ of work is about 1 kcal. Write
  FIT `total_calories` on a saved trainer ride. Put the same total on
  the companion dashboard. Keep power as the hero HUD number. Files:
  `crates/pp-session/src/stats.rs`, summary strings in `pp-view`,
  `crates/pp-record`, `docs/session.md`, `docs/recording.md`,
  `docs/ui.md`. Done when a finished trainer ride shows kcal on the
  summary and in the FIT file.
- [x] **C23. Ride summary heart-rate totals.** The session already
  computes average and max heart rate when a strap covered the ride.
  FIT writes those lap and session fields. The live summary list does
  not show them. The mockup in `docs/img/ui/summary.png` has **Avg
  heart**. Add average and max HR to the summary when the strap rule
  passes. Add min HR only if it helps read recovery; do not invent a
  value when the strap was absent. Files: `crates/pp-session/src/stats.rs`,
  summary rows in `crates/pp-view/src/shell/rows.rs`, `docs/ui.md`,
  `docs/session.md`. Done when a strap ride summary shows avg and max
  bpm, and a ride with no strap shows neither.
- [x] **C24. Heart rate as effort on a course.** FTP stays a power
  number. HR does not rewrite FTP today. Use the strap to show how hard
  the ride was: time in HR zone, avg/max HR on the ride log, and keep
  decoupling and efficiency factor where they already exist. Do not
  seed zones from `220 − age`. Prefer measured LTHR, resting HR, max
  HR, or an observed strap peak, as `docs/coaching.md` already says.
  Files: `crates/pp-session/src/coach.rs`, Metrics / Trends / summary
  strings, `docs/coaching.md`. Done when a strap ride leaves avg HR,
  max HR, and zone time the rider can read after the course.
- [x] **C25. FTP test path.** There is no dedicated FTP test course.
  The built-in Ramp test workout already estimates FTP. Tuning Loop is
  the quiet flat road for that test. Pair them: a clear FTP test entry
  that selects Ramp test and Tuning Loop, runs the protocol, and treats
  the ramp estimate as the training outcome on the summary. Do not add
  a new scenic course for this. Files: workout picker / title workout
  flow in `pp-view` and `pp-session`, `docs/workouts.md`,
  `docs/course.md`. Done when a rider can start an FTP test without
  hunting through free-ride course and workout rows, and the summary
  offers the ramp FTP on a real trainer ride.

Suggested order for coding agents: C1, C3, C5, C7, C8, C13, then the
rest. C2 can run beside C1 if the workers do not share a file. C22 and
C23 are training-summary slices and can follow C10. C25 can follow C7.

## Look later

Parked for `gemini-4-neon-high`. Do not start these on Composer. While
Gemini tokens are out, assign a slice to `grok-4.7-xhigh` only when the
owner asks for that fallback.

- [ ] **L1. Ground, mountains, trees.** Empty lawn, paper peaks, blob
  trees. One biome kit pass at a time.
- [ ] **L2. Rock and snow materials.** Striped mesas, sheet snow on
  Penguin Pass.
- [ ] **L3. Welcome to the Jungle finishing.** Live ride versus
  `docs/img/art/concept-jungle-day.jpg`. Visual review still open in
  `docs/courses/jungle-kit.md`.
- [ ] **L4. Lonely Road title vista.** Live title was a tan empty field.
  Showcase wheat is kinder than the title camera.
- [ ] **L5. Endless Road world.** No landmarks, climb cues, or horizon;
  alpine only.
- [ ] **L6. Gravel identity.** Reads as Millbrook countryside with the
  town deleted.
- [ ] **L7. HUD clutter and coverage.** Live ride breaks the `ui.md`
  20% budget. Restyle chips, Riders card, elevation strip.
- [ ] **L8. Minimap restyle.** Draft widget, mockups, `./x shots`
  judgement, optional landmark diamonds. See `docs/minimap.md`.
- [ ] **L9. Night readability.** `moon-night.png` loses the rider
  outside the headlight.
- [ ] **L10. Weather on the ground.** Wet cobbles, snow on the road, no
  rainbow during snowfall.
- [ ] **L11. Rider mesh close-up.** Face, hands, kit. Rider & bike
  staging on the cobble seam.
- [ ] **L12. Cameras keep the rider.** Drone / high camera loses the
  rider. Spectator mannequins.
- [ ] **L13. Course picker map and profile.** Grade colour, real
  elevation profile, start mark. Mockup is
  `docs/img/ui/course-picker.png`.
- [ ] **L14. Workout interval bars.** Postage stamps; unreadable from
  the saddle.
- [ ] **L15. Metrics peak-power curve.** Coaching pitch with no curve
  on the shot. Data plumbing can land first on the code lane; the
  chart look stays here.
- [ ] **L16. Progress bar look.** Yellow bars read as loading meters.
- [ ] **L17. Title and ride staging.** Title 3D view, empty lawn,
  marketing frames that still say Simulated rider.
- [ ] **L18. Refresh showcase and Steam shots** after the live UI and
  world move. Inspect `./x shots`.
- [ ] **L19. README weather adjectives.** Volumetric clouds, cratered
  moon, double rainbows. Rewrite after L9 and L10, or tone the copy
  down to match the stills.

One look slice per worker. Do not bundle L1 with L3, or L7 with L8.

## Owner

These need a person, a second device, or a listen. Coding agents should
not fake them.

- [ ] **O1. Mix listen.** Title bed, drivetrain, wind, coast click,
  breathing, fish, menu clicks. Update `docs/sound.md` from ears.
- [ ] **O2. Two-machine LAN ride-together.** Direct UDP and mDNS on a
  real network. Update `docs/multiplayer.md`.
- [ ] **O3. Steam live client.** Lobbies, invites, relay,
  `+connect_lobby`. Needs Steam running.
- [ ] **O4. Deck Game Mode.** BLE trainer ride, 800p frame rate, Steam
  Link. See `docs/steam-release.md`.
- [ ] **O5. Flatpak install and sandbox BLE.** `docs/flatpak.md`.
- [ ] **O6. macOS on a real Mac.** Notarization is a later ship step.
- [ ] **O7. Windows Bluetooth and gamepads.**
- [ ] **O8. OpenBikeControl first hardware ride.**
- [ ] **O9. Zwift Cog / Ride shift feel, Click v2 unlock.**
- [ ] **O10. Steam pre-generated AI disclosure** for coach voice clips.
- [ ] **O11. Other trainer brands.** Out of scope for this review.
  Keep using traces when a rider has the hardware.

## Later

Not Early Access polish. Recorded so they do not sneak into a look or
code slice.

- [ ] ANT+ radios
- [ ] Global events, clubs, chat, leaderboards
- [ ] Persistent world / drop-in rides
- [ ] In-game route editor
- [ ] Internet join codes for non-Steam riders
- [ ] Unlockable rider cast
- [ ] Coast auto-pause
- [ ] First-run pairing wizard beyond C5 and C9
- [ ] Companion dashboard off-by-default, if the owner wants that
  privacy change

## How to pick the next slice

1. Take the first open **Code now** item whose files are free.
2. Leave **Look later** parked unless Gemini is back, or the owner
   assigns Grok 4.7 XH as the fallback.
3. Leave **Owner** items until someone can ride, listen, or open a
   second machine.
4. After a slice lands, tick the box here and update the topic doc.

## Related docs

- [game-review.md](game-review.md) — the critique this plan comes from
- [roadmap.md](roadmap.md) — Early Access and 1.0 gates
- [ui.md](ui.md) — HUD budget and mockups
- [minimap.md](minimap.md) — draft map
- [jungle-kit.md](courses/jungle-kit.md) — jungle finishing
- [world-building.md](world-building.md) — Endless and jungle gaps
- [coaching.md](coaching.md) — HR zones, decoupling, trends
- [recording.md](recording.md) — FIT summary fields
