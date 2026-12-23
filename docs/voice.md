# Coach voice

Sparse spoken encouragement during a ride.

## Status

Catalog is in [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json), beside the Puck and Zephyr Ogg clips. Settings, the Godot-free director in [`crates/pp-view/src/voice.rs`](../crates/pp-view/src/voice.rs), and Effects-bus playback in [`crates/pp-godot/src/sound.rs`](../crates/pp-godot/src/sound.rs) are wired. The game speaks on ride.

## What

Sparse spoken encouragement during a ride, delivered by a coach or announcer. This is not voice chat, not menu narration, and not live speech from the rider.

The game will ship finished audio clips and play them as one-shots, the same family as fish chimes, bells, and crowd cheers. Two announcers ship: male (Puck) and female (Zephyr). The rider chooses Off, Male, Male reduced, Female, or Female reduced. Reduced keeps that voice and speaks less often. The default is Male.

Spoken lines come from [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json). Each cue has a stable id, a trigger description, a priority, and one or more variant lines with stable line ids. The same text is baked for both voices.

## Why

Indoor rides benefit from a few spoken cues. The owner does not want to record their own voice.

Godot and OS text-to-speech on this Linux and Steam Deck layout is eSpeak through speech-dispatcher. It works, and it sounds like a robot. That voice would fit a cyberpunk mascot ride; it does not fit Penguin Pass, and the game will not pivot to match a cheap voice.

Ride-time synthesis is a poor fit. The game is offline-first. Tests must not open the public network. Linux voices vary by machine. Steam treats live-generated AI as a stricter disclosure than pre-generated clips baked into the build.

Cloud Text-to-Speech was the first Google path considered. It wants a Cloud API key, service account, or access token. An OAuth client id and client secret is the login pair used by Health and YouTube-style APIs and cannot call speech synthesis by itself.

Gemini TTS with `GEMINI_API_KEY` produced a usable clip on this machine. Auditioning sample lines across the local prebuilt set, the owner narrowed male versus female to Puck (male, upbeat) and Zephyr (female, bright). Preference split, so both ship and the rider chooses.

## How

Bake offline, play offline.

1. Copy `.env.example` to `.env`. Set `GEMINI_API_KEY` from https://aistudio.google.com/apikey. `.env` is gitignored. Never commit the key or paste it into chat.
2. Review and lock [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json).
3. Audition with `python3 tools/tts_gemini.py`. Commands: `voices`, `say "Way to go!" --voice Puck --play`, `pack --voice Zephyr --play`. Clips write under `target/tts-audition/<voice>/`.
4. Bake the locked catalog: the same script text in both Puck and Zephyr. Keep punctuation that helps delivery. Put CAPS on the one punch word that should land harder. Do not send `speech_metadata` on this bake path: a listen test read the style string aloud.
5. Keep the Gemini WAV as a local master under `target/tts-audition/`. Trim, peak-normalize, and encode Ogg Vorbis like the other ride sfx in [sound.md](sound.md) and [assets.md](assets.md). Ship the `.ogg` files under `godot/assets/sfx/voice/`, with `LICENSE.txt` and `SOURCE.md`. The ride sound player loads `.ogg` only.
6. Runtime: `pp-view` owns the director (triggers, priority, cooldown, line pick) and the chosen announcer. `pp-godot` plays the clip on the Voice bus. The frame loop never calls Gemini, Google Cloud, or the network.
7. Setting: Announcer Off / Male / Male reduced / Female / Female reduced. Default Male. Off is silent. Reduced keeps the chosen voice, still speaks urgent finish and record lines, and holds idle and climb chatter longer. One announcer for the whole ride; do not swap mid-ride. Announcer volume is 0 to 100 and defaults to 95.

Crate ownership when it lands:

| Concern | Crate |
| --- | --- |
| Director, triggers, cooldown, line pick, setting labels | `pp-view` |
| Settings persistence | `pp-session` (`settings.toml`) |
| Playback | `pp-godot` sound player |
| Word catalog | [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json) |
| Bake tool | `tools/tts_gemini.py` (not linked into the game) |

### Playback director

One director decides whether to speak. Behaviour below is the design target; exact constants may move slightly during implementation, but overlapping speech and chatty hills are out of scope.

**Off.** Play nothing.

**Single channel.** While a clip is playing, do not start another. No overlapping speech.

**Look-ahead (~100 m).** Before spending a moment on idle encouragement, the director checks whether a scripted cue is coming soon: segment start or end, a remaining-distance mark, or course end. If one is pending in the window, do not fire `keep_going` for that moment.

**Priority.** When several cues are eligible in the same tick, speak the highest priority (see catalog). Drop a stale pending `keep_going` rather than queue a backlog.

| Cue | Priority |
| --- | ---: |
| `personal_record` | 100 |
| `ghost_beaten` | 92 |
| `course_end` | 90 |
| `personal_record_missed` | 88 |
| `workout_end` | 87 |
| `remain_50m` | 75 |
| `climb_end` / `sprint_end` | 70 |
| `workout_soon` | 66 |
| `workout_hard` | 65 |
| `workout_easy` | 64 |
| `remain_500m` | 62 |
| `remain_1km` | 60 |
| `remain_2km` | 55 |
| `course_start` | 50 |
| `climb_start` / `sprint_start` | 46 |
| `hairpin` | 35 |
| `climb_steep` | 30 |
| `climb` | 25 |
| `cadence_drop` | 20 |
| `descent` | 15 |
| `keep_going` | 10 |

**Cooldown.** After any spoken line, wait a random **60–240 s** before another **non-urgent** line. **Urgent** cues may speak sooner: `personal_record`, `personal_record_missed`, `ghost_beaten`, `course_end`, `climb_end`, `sprint_end`, `workout_end`, and `remain_50m`. Urgent lines still never overlap an active clip.

**Idle (`keep_going`).** If no scripted cue is pending in the look-ahead and the cooldown has elapsed, pick a random line from `keep_going`. Do not immediately repeat the same line id for that cue.

**Line pick.** For any cue, choose uniformly among its lines except avoid reusing the last line id played for that cue.

### Triggers

**Course start.** Speak `course_start` once when the ride begins.

**Course end.** Speak `course_end` once when the lap or finite course finishes. Endless road has no `course_end` and no course-level remaining-distance marks.

**Segments.** Hook existing segment events from [segments.md](segments.md): start on `Entered`, end on `Finished`. The lap uses `course_start` and `course_end`, not a second segment line. A climb uses `climb_start` and `climb_end`. A sprint uses `sprint_start` and `sprint_end`. When `Finished` sets `record`, use `personal_record` instead of the matching end cue. When a stored best exists and `record` is false, use `personal_record_missed` instead of the matching end cue. A first finish with no stored best uses the ordinary end cue.

**Ghost.** `GhostBeaten` speaks `ghost_beaten`. That line wins over a plain lap finish.

**Remaining distance.** Each mark fires once per effort: 2000 m, 1000 m, 500 m, 50 m (`remain_*` cues). If a timed segment or climb is in progress, remaining distance is to **that** segment’s finish. Otherwise remaining is to the lap or finite course finish. Skip a mark when the effort is already shorter than that distance (no 2 km call on a 1.5 km lap). The 50 m mark is the last distance call; 25 m and 10 m are too close for a spoken sentence. The finish cue covers the line itself.

**Climbs.** `climb` when grade stays at or above **5%** and below **10%**. `climb_steep` when grade stays at or above **10%**. Require the grade to hold briefly so flicker does not retrigger; climb chatter still obeys the idle cooldown and must not fire every few seconds on a long hill. When both climb cues could apply, `climb_steep` wins by priority.

**Descents.** `descent` when grade stays at or below **-3%** for a brief hold and the rider is still rolling. Recovery talk, not a push. It obeys the idle cooldown.

**Hairpins.** When the rider approaches a planned climb hairpin from [segments.md](segments.md), speak `hairpin`. One line per hairpin, and only if the director is free.

**Cadence.** Speak `cadence_drop` only when cadence is reported, the rider is still pedalling under load, and cadence stays low for a brief hold. Skip the cue when cadence is unknown, when the rider is coasting or stopped, and on a descent recovery. It obeys the idle cooldown so it cannot nag every few seconds.

**Workouts.** Hook existing workout events from [workouts.md](workouts.md). A hard or targeted step speaks `workout_hard`. A recovery step speaks `workout_easy`. `WorkoutStepEndingSoon` speaks `workout_soon`. `WorkoutFinished` speaks `workout_end`. Workout `textevent` strings stay on the console; the coach does not read them aloud. Countdown ticks stay as they are.

### Silence and mix

Pause, menus, title, and confirm dialogs stay silent (same idea as rider breathing in [sound.md](sound.md)). Duck music lightly while a line plays. Crowd cheers stay; coach voice does not replace them. Coach loudness follows `announcer_volume`, not the effects slider.

## Choices

**Decided**

- Bake clips; do not speak with OS TTS at ride time.
- Do not call Gemini or Cloud TTS from the running game.
- Gemini TTS for baking, keyed by `GEMINI_API_KEY`.
- Two announcers, male and female, rider option.
- Ship voices: Puck and Zephyr (see catalog).
- Setting includes Off.
- Sparse encouragement, not constant chatter.
- One director; no overlapping speech.
- Priority table and cooldown bands as in Playback director.
- Crowd cheers stay; voice does not replace them.
- First-pass catalog in [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json).
- Remaining-distance marks: 2 km, 1 km, 500 m, 50 m.
- Climb and sprint efforts have their own start and end lines.
- Missed PR, ghost beaten, cadence drop, descent recovery, hairpin, and workout steps are in the catalog.
- Emphasis uses CAPS on one punch word. Style metadata is not used on the bake path.

**Still open (next work)**

- Owner review and lock of catalog wording.
- Capture and pick takes per line id.
- Capture and pick takes per line id.
- Exact grade-hold seconds for climb and descent retrigger guards.
- Exact cadence-drop threshold and hold time.
- Shipped file format and folder layout (likely one file per stable line id per voice).

**Rejected**

- Owner recording.
- Godot or OS TTS as the shipped voice.
- Runtime TTS.
- One voice only, with no setting.
- Random male or female swap during a ride.
- `speech_metadata.style` on the current Gemini bake path, because a listen test spoke the style string.

## Licence and shipping

This is not legal advice. It records the published terms checked on 23 December 2026 and the owner's decision to proceed.

Current `godot/assets/` files except the font and the coach-voice clips are CC0. Gemini-baked clips are not CC0. They are also not exclusive: Google may generate the same or similar audio for someone else.

The [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms), effective 23 March 2026, say Google will not claim ownership of generated content, and that the developer is responsible for how that content is used. The same terms say the API is for professional or business use. Baking coach clips for a game that may be sold is that developer use.

The older [Google APIs Terms](https://developers.google.com/terms), section 5(e), restrict copying and distributing content returned from the APIs unless that use is expressly permitted. The Gemini Additional Terms then discuss generated content and control when the two documents conflict. Those Additional Terms do not contain a sentence that says the clips may be bundled in a paid game. Google's forum staff have declined to give a written yes for that bundling case.

The project will proceed with bake-offline clips anyway. The owner accepts that residual terms risk. The shipped game must not call Gemini, Google Cloud, or any other speech API. Runtime speech would make the game an API client and would pick up extra rules, including the under-18 restriction.

Bake on a paid Gemini API project when billing is available. Free quota and paid quota differ mainly in how Google may use the prompts, not in a published split of commercial output rights. Paid use is the cleaner default for a sold build.

Before any clip ships:

- Add a licence row in [assets.md](assets.md), with `LICENSE.txt` and `SOURCE.md` naming Gemini TTS, the model, the voice, the bake date, and the terms URLs above.
- Credit Gemini TTS as the source. Do not use Google logos or wording that implies endorsement.
- Complete Steam's content survey pre-generated AI disclosure for the synthetic voice.
- Keep tests offline. Baking stays a local developer step.

If a later review or a written Google answer forbids bundling, replace the clips. Until then, keep the source notes with the files.

## Next steps

1. Listen to the baked Puck and Zephyr clips and retake any line before release.
2. Complete Steam's pre-generated AI disclosure before a build that ships these clips.

**Done:** Director in `pp-view` (triggers, priority, cooldown, line pick) and Effects-bus playback in `pp-godot`. Pause, settings, title, and confirm stop the voice player immediately; leaving the ride clears per-ride state (course start, remain marks, hairpins) so the next ride starts fresh.