# People style: crowds and riders

How human figures look and how they are built. The reference is
`pp_fan_cheer_a` ([script](../tools/models/pp_fan_cheer_a.py),
[picture](../tools/models/previews/pp_fan_cheer_a.png)). A new or reworked
person should look like they came from the same place she did.

World colour and materials stay in [art-direction.md](art-direction.md). The
rider cast and unlocks stay in [rider-direction.md](rider-direction.md).

## The look

- **Cartoon, but human.** Real proportions, slightly large eyes, simple clean
  shapes. No photoreal skin and no toy-block limbs.
- **One continuous body.** Shoulders, elbows, and cloth bend. No visible joints,
  ball shoulders, or gaps between parts.
- **Relaxed stance.** Weight on one leg, feet turned out a little, soft elbows.
  Never straight and symmetrical.
- **A real face.** Cheekbones, jaw, chin, eyelids, brows, and a mouth with an
  expression. Keep cheeks and jaw lean unless the character calls for more.
- **Real hands.** Separate fingers and a thumb, slightly curled.
- **Clothes are clothes.** They sit off the body, with hems, cuffs, collars, and
  a few broad folds. No fine wrinkle noise.
- **Hair in big locks** with a clear outline, not a helmet and not strands.

## Make each person different

Recolouring one body is not a new person. Change at least four of these:
age, height, build, face shape, skin tone, hair, outfit, stance.

A group should read as different people from their outlines alone. A child needs
child proportions, not a scaled-down adult.

## Movement

Every fan has `Idle`, `Wave`, and `Cheer` loops. Feet stay planted unless the
move is a jump. Hips, chest, and head follow the arms, slightly late. Give each
person their own version of the cheer, such as clapping, a fist pump, or a
cowbell, so a group does not move in step.

## Technical contract

| Item | Rule |
| --- | --- |
| Mesh | One joined, smooth-shaded mesh on one armature |
| Skin weights | At most 4 bones per vertex |
| Triangles | At most 12,000 for a fan near the road |
| Far version | About 3,000 to 4,000 triangles, if the in-game measurement calls for it |
| Material | One matte opaque material with `COLOR_0` |
| Space | 1 unit = 1 m, faces glTF -Z, soles at 0 |
| Skeleton | Same bone names as `pp_fan_cheer_a` for every fan |
| Clips | `Idle`, `Wave`, and `Cheer`, each a seamless loop |

## Crowds: how they are built and loaded

Sculpting, rig, loops, export, and previews are shared in
[`pp_people_base.py`](../tools/models/pp_people_base.py). Each
`tools/models/pp_fan_<name>.py` holds only that person's body, face, clothes, and
moves. A normal run writes the glTF, its `cast.json` row, and one picture in
`tools/models/previews/`. `-- --draft` leaves the game's files alone while you
work on someone.

[`pp_place::crowds`](../crates/pp-place/src/crowds.rs) decides who stands where
and which clip they play. `plan_course_crowds` in
[`pp-world-mesh/src/scenery/crowds.rs`](../crates/pp-world-mesh/src/scenery/crowds.rs)
places the start and roadside groups in the bake.
[`crowds.rs`](../crates/pp-godot/src/world/crowds.rs) spawns the skinned scene
and plays it. A new person needs a script, a
`FanVariant`, and a place in a climate pool.

After replacing a glTF, run [`tools/import-assets.sh`](../tools/import-assets.sh).
The game prefers Godot's imported copy, so it would otherwise keep showing the
old person.

## Riders: next

Riders share the face, hands, hair, and cloth rules above. They differ in two
ways:

- **The pose solver stays.** [`pp-rider`](../crates/pp-rider/src/pose.rs) keeps
  feet on the pedals and hands on the bars. The plan is a skinned body whose
  bones follow those same transforms, in place of the separate rigid limbs.
  This is not built or tested yet.
- **The view is from behind.** The chase camera shows the back, hips, legs, and
  helmet for the whole ride, so those get the detail first.

Start with one rider, `nils`, and get a sign-off before the others. The bikes do
not change.

## Review

Show a full-body picture, a face close-up, a turnaround, and the moving loops
(`-- --draft --only hero,face,turn,motion,gif`). Delete everything but the
full-body picture afterwards.
Check for:

- skin poking through clothes, or holes at the armpit, collar, and hem
- pinched elbows, shoulders, or knees at the ends of each move
- a face that still reads at roadside distance
- someone who looks like an existing person in different clothes
