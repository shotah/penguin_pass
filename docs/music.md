# Music

Penguin Pass plays one bundled title track on the menu, and a shuffled
rotation of ride tracks during the ride. A folder of the rider's own files
can replace the ride rotation. The title track stays the bundled one.

The bundled ride songs have been listened to on the machine that added the
starter set. Overall the mix is not bad; one unnamed track is not a
favourite. The lengths below are what Godot 4.7.2 reports from the files.

## What plays

`MusicPlayer` is a `Node` with two `AudioStreamPlayer`s. They crossfade on a
bus named `Music`, created in code if it is missing, and sent to Master. The
bus is the volume control, so a later effects bus can sit beside it.

The title track loops. Ride tracks play once, then hand off with a short
crossfade (half a second). Changing between the title and the ride takes
about 1.5 seconds. Setting the same scene again does not restart the stream.

The ride order is a shuffle. Every track plays once before any repeat, and
the next cycle does not open on the track that just finished when there are
at least two. A missing or unreadable file is skipped with one stderr line.
An empty library is silent.

Bundled ride tracks carry **song moods**: granular arrangement tags on each
`music.json` row. The nine buckets are `still`, `village`, `bright`,
`whimsy`, `cruise`, `drive`, `heroic`, `chase`, and `void`. They describe
the arrangement, not the course geometry.

Each course still has a **course mood** (`energetic`, `cruising`, or
`solitary`) that picks which bundled songs may play when nothing more specific
is active. A track joins the playlist when any of its song moods is allowed
for that course mood:

| Course mood | Song moods allowed |
| --- | --- |
| solitary | still, void |
| cruising | village, bright, cruise |
| energetic | drive, heroic, chase |

An empty `moods` array on a manifest row still means every course mood. A
rider folder ignores mood filtering and shuffles every playable file.

### Area, segment, and altitude music

During the ride, `ZoneMusicTracker` (`pp-view`) resolves a **palette** each
frame. The bundled rotation or a custom folder still supplies the actual
files; palettes only narrow or pin which bundled songs may play, unless the
rider picked a folder.

**Priority** (highest wins):

1. Custom **user music folder** — when Settings points at a folder with at
   least one playable file, the ride shuffles that folder and ignores palette
   changes (area and segment specs do not swap tracks).
2. Active **`NamedSegment.music`** on the segment the rider is inside — commits
   immediately with a segment crossfade.
3. **`CourseZone.music`** on the zone under the wheels — debounced zone change
   (see transitions below).
4. Automatic **`village-lane`** default — when the zone enclosure is
   `village-lane` and the course mood is not `solitary`, palette `village`
   (debounced like other zones).
5. Route **`music_altitude`** bands on `route.json` — elevation windows with
   optional `min_m` / `max_m` and a `music` spec each.
6. Theme **`audio.music_altitude`** on the active theme JSON — same band shape,
   skipped when the course mood is `solitary`.
7. Course **`mood`** — fallback palette from the table above via
   `MusicPalette::from_course_mood`.

**Supported `music` values** on zones, named segments, and altitude bands:

- Any granular mood id, or a comma-separated list (e.g. `"drive,heroic"`) —
  union of those moods.
- `"track:<file>"` — one dedicated bundled file by bare name (e.g.
  `"track:town-theme-rpg.mp3"`).
- `"silent"` — fade ride music out so ambience owns the moment.
- Legacy course moods (`energetic`, `cruising`, `solitary`) — still parse as
  palette shortcuts.

**Transitions:**

- **Zone changes** use a staggered S-curve: outgoing fade (~2 s), optional gap
  (~1.2 s), then incoming fade (~2.2 s). `ZoneMusicTracker` also **dwells**
  ~2 s on a pending palette before committing and enforces an ~8 s **cooldown**
  between committed zone changes so short zone flicker does not constantly
  restart music.
- **Segment entry** uses a **prompt crossfade** (~1.1 s) and resets zone dwell
  and cooldown.
- **`silent`** zones and palettes fade out smoothly (~2.5 s) without starting
  a replacement track until a non-silent palette wins again.
- **Compatible-track hold** — when the new palette still allows the file that
  is already playing, the director keeps the current stream (no unnecessary
  crossfade).
- **Altitude bands** use ~15 m **hysteresis** at band edges so elevation
  flutter does not flip palettes every frame.

See [course.md](course.md) for optional `music` on `zones` and
`named_segments`, and `music_altitude` on the route root.

Bundled rows may also carry **listen-context tags** (`tags` in `music.json`).
They preserve how each track was heard when it was added. Tags do not change
which course playlist a song joins; playlist filtering stays mood-only. Later
features can pull by tag, for example `jrpg`, `crystal`, `eight-bit`, or
`mario`, without reshuffling the ride rotation.

Volume is a 0–100 slider. The bus gain is the square of that fraction,
converted with `20 log10`, so 100 is unity (0 dB) and the steps feel closer
to equal loudness than a straight gain. 60 is the default, about −8.9 dB.
0 mutes the bus and pauses the streams so they stop decoding. The pause
menu ducks the bus by another 12 dB without pausing.

The disk read for a track runs on a worker thread when the file is on disk
(`res://` in the editor, or an absolute path). The main thread only turns
the bytes into a stream. Inside an exported pack the file is not a loose
file, so Godot's `load_from_file` reads it from the PCK on the main thread.

## Formats

Godot loads these at run time, with no import step:

| Extension | Loader |
| --- | --- |
| mp3 | `AudioStreamMP3.load_from_file` |
| ogg | `AudioStreamOggVorbis.load_from_file` |
| wav | `AudioStreamWAV.load_from_file` |

Anything else is skipped. The reason names the extension, for example
`FLAC is not supported`. Hidden files are ignored. Names are matched
without caring about case.

A rider folder is an absolute path. It is used for the ride only when it
contains at least one playable file. Otherwise the bundled rides play.
`set_user_folder` returns a line such as
`3 tracks found, 2 skipped (FLAC is not supported)`.
"Now playing" for those files is the file name without the extension,
with hyphens and underscores turned into spaces.

## Bundled tracks

The starter set is in `godot/assets/music/`. `music.json` is the manifest.
`CREDITS.md` is the same list as a table.

Every bundled track is CC0 1.0. That is the rule for this folder: no CC-BY,
no "royalty free" site licence, nothing whose author is unclear. CC0 does
not require credit. The credits file is there so the Steam page can name
the authors anyway.

| Title | Artist | Role | Length |
| --- | --- | --- | --- |
| Zen Theme | beardalaxy | title | 2:32 |
| Cyber March | iamoneabe | ride | 4:04 |
| Bathing in the sun electronic | Pro Sensory | ride | 3:44 |
| Pro Sensory | Pro Sensory | ride | 2:56 |
| Rocking the Synth Machine | Pro Sensory | ride | 2:16 |
| Forever | Pro Sensory | ride | 1:59 |
| Intense Fight | Pro Sensory | ride | 1:46 |
| Awake! | cynicmusic | ride | 0:57 |
| Battle Theme A | cynicmusic | ride | 1:36 |
| Cave Theme | Brandon75689 | ride | 4:40 |
| Crystal Cave | cynicmusic | ride | 0:50 |
| Cyberpunk Moonlight Sonata | Joth | ride | 1:57 |
| Bossa Nova | Joth | ride | 1:00 |
| The Field Of Dreams | pauliuw | ride | 1:25 |
| My Very Own Dead Ship | yd | ride | 3:46 |
| Observing the Star | yd | ride | 2:14 |
| Snowfall | Kistol | ride | 1:01 |
| Town Theme RPG | cynicmusic | ride | 1:37 |
| Tragic Ambient Main Menu | brandon75689 | ride | 1:40 |
| Banana Track | skrjablin | ride | 2:04 |
| Battle Theme B | cynicmusic | ride | 1:06 |
| Bouncy Tune | Ado | ride | 0:57 |
| Chase! | Wolfgang_ | ride | 1:17 |
| Darkness Road | MintoDog | ride | 2:00 |
| Flowerbed Fields | Zane Little Music | ride | 1:46 |
| Galactic Temple | yd | ride | 2:53 |
| Honey Bear | TinyWorlds | ride | 1:20 |
| On The Road Again | Pro Sensory | ride | 1:32 |
| Outer Space Loop | wipics | ride | 1:10 |
| Second Cruise | congusbongus | ride | 4:41 |

The bundled library is sized for long indoor sessions: riders stay on the bike
for an hour or more, so the rotation should keep offering fresh CC0 music without
swapping folders mid-ride. Keep the whole `godot/assets/music/` folder under
**100 MB**.

## Adding a track

1. Confirm CC0 on the track's own page. If the page is not CC0, do not add it.
2. Save the original mp3 or ogg. Do not re-encode. Use a lowercase hyphenated file name.
3. Keep the whole `godot/assets/music/` folder under 100 MB.
4. Add a row to `music.json` (`file`, `title`, `artist`, `role` of `title` or `ride`, `duration_secs`, `source_page`, `download_url`, `licence`, `retrieved`, `sha256`, `moods` using only the nine granular song moods above, and optional `tags` from the allowed listen-context list in `pp-view`) and the same facts to `CREDITS.md`.
5. `duration_secs` is Godot's `get_length()` for that file, not a guess.
6. One `title` row. Extra title rows are ignored. `ride` rows join the shuffle.
7. Run `godot/tests/music_check.sh`. It checks the manifest, that each file decodes, and that the rotation does not repeat inside a cycle.

The export preset already includes `assets/*`, which covers this folder.
No preset edit is required for the files to land in the PCK as raw bytes,
the same way the glTF and images do. Do not add `.import` files beside the
audio. Godot would then pack its imported stream instead of the file
`load_from_file` expects.

## Checks

`pp-view` holds the playlist rules and the unit tests. The Godot class is
`MusicPlayer` in `pp-godot`.

```text
CRATE=pp-view ./x test
godot/tests/music_check.sh
```

The script prints `PENGUIN_PASS_MUSIC_OK tracks=<n>` and exits 0.
