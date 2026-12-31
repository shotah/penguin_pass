# Sound

Ambience, effects, and coach voice sit on three buses, `Ambient`, `Effects`,
and `Voice`, beside the existing `Music` bus. The levels are decided in `pp-view` (`sound` module)
and played by `SoundPlayer` in `pp-godot`. Nobody on the machine that added
these files has heard them. Lengths, peaks, and seam gaps below are measured
from the files. Judge them by ear before shipping.

## What plays

The ride bed comes from each theme pack's `audio` block in
`godot/themes/<name>.json`. `pp-view` (`sound` module, `bed_for_theme`) turns
that into mix levels and stem ids; Godot's `SoundPlayer` loads each bed loop
from `res://assets/sfx/<id>.ogg` (the id has no `.ogg` suffix in JSON).

World sources play through `AudioStreamPlayer3D`: the running-water loop,
the crowd bed, crowd cheers and applause, the alpine cowbell, and tropical
jungle bird calls. One stream
player follows the nearest water point each tick (crossing midpoint or
`Field::river_edge_distance_m` edge). The crowd bed follows the nearest
roadside cluster or finish-arch cue already used for crowd proximity. Bike
layers (breeze, birds, wind, freewheel, breath, tyre) and UI cues stay on
2D `AudioStreamPlayer`s. `pp-view` still owns proximity fades, pause
ducking, and the volume sliders; Godot pans those world sources. An
`AudioListener3D` rides on the active ride camera and is made current, so
chase, handlebar, drone, and helicopter hear from that view.

`audio.ambience` picks the mix profile. `desert` uses the dry-wind and
insect layout. `tropical` uses a humid canopy-and-wildlife two-loop layout,
suppresses the cowbell, and schedules periodic tropical bird calls
(`jungle-bird.ogg`). Any other id
(including `alpine`) uses the alpine profile with cowbell. `wind_loop` and
`extra_loop` pick the two looping stems. On alpine and tropical profiles,
`wind_loop` drives the open breeze layer and `extra_loop` drives the birds
(or wildlife) layer. On a desert profile, `wind_loop` is the dry wind bed
and `extra_loop` is the insects bed. A later biome can keep an alpine-style
or tropical profile and point at new clip ids in JSON without more Rust
changes.

Shipped `alpine.json` and `desert.json` still use the same stem ids as
before (`alpine-breeze` with `alpine-birds`, and `desert-wind` with
`desert-insects`). `jungle.json` uses `audio.ambience` `tropical` with
`jungle-canopy` and `jungle-wildlife`, and `farmland.json` keeps the alpine
profile. See [assets.md](assets.md).

Alpine-profile rides get birds and a light breeze. The breeze gets louder with
height and with a steeper grade. Every so often a cowbell is scheduled as a
one-shot; tropical-profile rides omit it. A running-water loop (`stream.ogg`)
plays on every theme near water:
the game takes the minimum horizontal distance from the rider to either the
nearest crossing midpoint or the nearest authored river edge
(`Field::river_edge_distance_m`), then fades the layer in within 55 m (loudest
within 8 m). That covers bridges, riverbanks, towpaths, and quays. The loop is
seamless and runs continuously while the mix is up; level follows proximity,
not a random timer.

A roadside crowd layer (`crowd-ambience.ogg`) fades in within 54 m of any
roadside spectator cluster or segment finish arch (full level within 16 m) on
the `Ambient` bus, ducking on pause and menus. Entering close range while
riding triggers alternating cheer and applause one-shots (`crowd-cheer.ogg`,
`crowd-applause.ogg`) on a 12-second cooldown. Finishing a segment or lap
adds a celebratory roadside cheer alongside the finish stinger. Storing a
segment, lap, climb, or sprint personal record instead plays the record sting
with `pr-fanfare.ogg` and `pr-applause.ogg` on the effects bus (no roadside
cheer on that finish).

Tropical-profile rides mix humid canopy air (`jungle-canopy.ogg`) and
wildlife (`jungle-wildlife.ogg`) with a fuller low-elevation canopy bed than
alpine, omit the cowbell, and schedule periodic spatialized bird-call
excerpts from `jungle-bird.ogg` on the `Ambient` bus (every 14–28 s with
slight pitch and alternating canopy panning).

Desert-profile rides get a drier wind loop and a bed of cicadas with crickets
under them. No scheduled desert one-shot ships yet. Commons hawk calls were
CC-BY-SA, so no hawk clip was added.

The tyre hum and the drivetrain whirr are computed (pitch and level follow
speed, cadence, and power) and written to the log. No CC0 recording of
either was found, so those two layers are silent. The freewheel is a real
recording of an object brushed across bicycle spokes, not a freehub pawl.
It plays only while coasting: rolling faster than a walk (above 2 m/s to
start, below 1.3 m/s to stop) and the legs are quiet (cadence under 8 rpm
or power under 8 W to start; both cadence at least 18 rpm and power at least
20 W to stop). An unreported cadence is not treated as zero. The level fades
in and out over 0.2 seconds. Its pitch follows speed.

Wind in the ears starts above 30 km/h and is stronger on a descent. Breathing
follows the power zone, blended with heart rate when a strap is connected.
It is quiet, it is off unless Rider breathing is On, and it stops while
paused. The title screen keeps a quieter ambience and no bike. Pause and the
settings page fade the bike out and leave the bed playing.

Short cues (fish, powerups, segments, the lap bell, menus) are on the
effects bus. The fish pitch rises with the combo. The old generated fish
blip is gone.

**Coach voice.** Sparse spoken encouragement uses baked one-shots on a dedicated Voice bus through a dedicated player (not the six-slot stinger pool), with director cooldowns and light music ducking while a line plays. `announcer_volume` sets that bus. Word list in [`godot/assets/sfx/voice/voice-cues.json`](../godot/assets/sfx/voice/voice-cues.json); triggers, director, announcer choice, bake workflow, and licensing are in [voice.md](voice.md).

## Settings and silence

`ambient_volume`, `effects_volume`, and `announcer_volume` are 0–100, stored
like `music_volume`. `announcer_volume` defaults to 95 so the coach stays
clear of music and effects. `announcer` is `off`, `male`, `male_reduced`,
`female`, or `female_reduced` and defaults to male. Reduced keeps the same
voice and speaks less often. The menu cycles the choice. See [voice.md](voice.md).
`rider_breathing` is a bool and defaults to off. Older settings files pick
up the defaults.

`--no-sound` starts the Ambient, Effects, and Voice buses silent. `--sound` keeps them on. Smoke, the
picture and bench scripts, `--headless`, and `--quit-after` are silent
unless `--sound` or `--sound-capture` is on the command line.
`--sound-capture <file.wav>` records about nine seconds of a scripted ride
(pedal, sprint, coast, one fish, pause) and quits. That launch should also
pass Godot's `--audio-driver Dummy` so the mix is real and the speakers are
not.

The log line `PENGUIN_PASS_SOUND files=<n> missing=<n>` is printed at
startup. `missing` counts required files only. A layer line
`PENGUIN_PASS_SOUND <name> level=.. pitch=..` is printed when that layer
moves, and `coasting=0` or `coasting=1` when the freewheel gate flips.

## What was measured

That dummy-driver capture was not listened to by ear. A capture with Godot's
dummy driver (`--sound-capture`, music off, buses at 80) wrote 8.82 s at
44.1 kHz.
The loudest sample was 0.263, so the mix did not clip. Per-second RMS was
about 0.027, 0.015, 0.037, 0.027, 0.028, 0.025, 0.041, 0.046, then 0.008
on the last second, which is the pause: ambience only. The freewheel is
not separable from the wind in that file with a crude high-band check.
The log is the evidence for the gate: `coasting=0` and `ratchet=0.00`
while pedalling and sprinting, `coasting=1` and `ratchet=0.62` on the
descent, then back to `0.00` after the pause fade. Tyre and drivetrain
levels move in that log and are not in the file.

Two bench runs of 240 frames, same build, dummy driver: average 6.95 ms
with sound forced off, 7.09 ms with `--sound`. That is 0.14 ms on the
average. The 95th percentile was 9.15 ms and 10.09 ms, and the slowest
frame was 10.73 ms and 12.21 ms. One pair of runs, so the tails include
noise.

On a real ride **2026-12-26** the mix read well on the bike: music,
breathing, and crowds were clear; birds blended into the ambience rather
than standing out as a separate layer. That listen was not an isolation pass
for wind or coasting click.

## First ride

Listen for these, in order:

1. On the title, the theme's bed: birds and a soft breeze on alpine or
   tropical profiles, or wind and insects when `audio.ambience` is `desert`. No
   bike yet.
2. As you start, a short open cue, then a road layer that is still missing,
   so the first thing under the music is the breeze plus, once you are
   turning the pedals, nothing from the chain. That gap is the missing
   drivetrain recording.
3. Above 30 km/h, a higher wind. On a descent it should be obvious.
4. Stop pedalling while still rolling. A clicking texture fades in over
   about a fifth of a second and rises in pitch with speed. It is spoke
   clicks, and it may not read as a freehub. It should fade out when you
   pedal again, not click off.
5. Turn Rider breathing on. It should stay quiet and deepen when the zone
   climbs. Turn it off if it bothers you.
6. Collect a fish. The pitch should step up with the combo. A golden fish
   is a different chime. A lap ends with a bicycle bell.
7. Open the menu. Ambience stays, quieter. Move, confirm, and back should
   be soft clicks, not beeps.
