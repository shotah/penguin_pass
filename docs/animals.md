# Pasture animals

Cows, sheep, and pigs graze in the pens beside the road. Each animal is one
skinned mesh built by a Python script in Blender. The game bends its bones
live, so the glTF files carry no animation clips.

The scripts are the source. Everything else under "Generated" is rebuilt from
them, so edit a script and rerun it.

![Pasture animals](../tools/models/previews/pp_animals_detail.png)

## Where things live

| File | Holds |
| --- | --- |
| [`tools/models/pp_animals_base.py`](../tools/models/pp_animals_base.py) | Shared code: sculpting, paint, the `Animal` class, skin weights, the grazing solve, export, previews |
| `tools/models/pp_animal_<kind>.py` | One kind of animal: [`cow`](../tools/models/pp_animal_cow.py), [`sheep`](../tools/models/pp_animal_sheep.py), [`pig`](../tools/models/pp_animal_pig.py) |
| [`tools/models/pp_animals.py`](../tools/models/pp_animals.py) | Rebuilds every `pp_animal_*.py` and the group previews |
| [`crates/pp-place/src/animals.rs`](../crates/pp-place/src/animals.rs) | `AnimalSpecies`, per-species tuning, and the `Herd` behaviour |
| [`crates/pp-place/src/animal_rig.rs`](../crates/pp-place/src/animal_rig.rs) | Bone names, leg solving, and `AnimalPose::bone_turns` |
| [`crates/pp-godot/src/world/animals.rs`](../crates/pp-godot/src/world/animals.rs) | `PastureHerd`, which loads the scenes and turns the bones |
| `godot/kits/*.json` | `herd` ops that say which animals stand where |

Generated:

| File | Holds |
| --- | --- |
| `godot/assets/penguin-pass/models/<asset_id>.gltf` and `.bin` | Mesh and skeleton |
| `godot/assets/manifests/cast.json` | One row per animal |
| `crates/pp-place/animal_rigs.json` | Joint positions and the grazing pose the game uses |
| `tools/models/previews/pp_animals_{lineup,detail,poses}.png` | Group previews |
| `godot/assets/penguin-pass/textures/animal_coat.png` | Shared coat grain, made only when missing |

## Rebuild

```sh
# Every animal and the group previews
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py"

# One kind. Also writes a review sheet per animal to tools/models/previews/
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animal_sheep.py"

# Only some, matched against asset_id
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py" -- --only sheep,pig

# Review sheets only, in target/shots/verify/animals/. Game files stay as they are
flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animal_pig.py" -- --draft
```

A good run ends with `PP_ANIMALS_OK`. After a real export:

```sh
tools/import-assets.sh   # otherwise the game keeps showing the old mesh
./x build                # picks up animal_rigs.json
CRATE=pp-place ./x test
```

## Add a breed

A breed reuses a body. In `pp_animal_cow.py`, subclass `Cow`, set `asset_id`
and `notes`, change the coat colours, `heavy`, `horn`, or `udder_size`, and
write `markings`. Override `extras` and call `super().extras()` to add
something worn, as `Simmental` does with its collar and bell. Add the class to
`ANIMALS`, then follow steps 3 to 5 below.

## Add a new kind of animal

1. Copy `pp_animal_pig.py` to `tools/models/pp_animal_<kind>.py`. Rename the
   class, set `asset_id` and `notes`, and reshape it. List the class in
   `ANIMALS`. `pp_animals.py` finds the file by its name.
2. Iterate with `-- --draft`, then run it without the flag to export.
3. In `crates/pp-place/src/animals.rs`, add a variant to `AnimalSpecies` and
   fill in each `match`: `manifest_id`, `walk_speed_mps`, `turn_rate_rps`,
   `stride_length_m`, `radius_m`, `kin`, and `habits`. The compiler points at
   every `match` except `kin`, which uses `matches!`.
4. Add the variant to `ALL` in the tests of `animal_rig.rs`.
5. Name it in a kit's `herd` op, in `species` or `species_variants`. The name
   is the variant in snake case, such as `cow_brown`. Record the asset in
   [assets.md](assets.md) and `godot/assets/penguin-pass/SOURCE.md`.

`pp-godot` needs no change for another four-legged animal.

## Shape an animal

Space is Blender metres: `+Y` forward, `+Z` up, `+X` right, hooves at 0.
Helpers that take one side's points mirror them.

| Hook | Job |
| --- | --- |
| `design` | Required. Set `body_l`, `neck_l`, `head_l`, `muzzle`, `joints`, `belly`, `front`, and `back` |
| `torso`, `neck`, `head` | Optional. Blend muscle, jowls, or wool onto those lofts. `M` is `P` mirrored to the right side |
| `paint` | Required. Return `(C, V, T, N)`, usually from `painted` |
| `extras` | Eyes, ears, tail, hooves, horns, and tack |
| `jaw` | Optional. Which head vertices chew |

`joints` needs `Body`, `Belly`, `Neck`, `Head`, `Jaw`, `EarR`, `Tail`,
`Tail2`, and `Tail3`. The base fills in the rest. `front` and `back` are dicts
of `f` (the leg's shape), `hip`, `knee`, `ankle`, and `hoof`
`(width, length, height, forward offset)`.

| Setting | Meaning |
| --- | --- |
| `voxel`, `tris`, `bounds` | Sculpting resolution, body triangle target, and the box the body must fit inside |
| `k_neck`, `k_head`, `k_leg` | How softly those parts blend into the body |
| `ao_scale` | Size of the animal against a cow (1.0). Scales shading and skin blending |
| `graze_head` | Total downward tip of the head while grazing, in radians |
| `graze_dip` | Body lean in radians and sink in metres while grazing |
| `graze_clear` | Gap left between muzzle and grass |

Building blocks:

- `torso(rows)` takes `(y, top, bottom, half_width)`.
- `limb(x, rows)` takes `(z, y, front, back, half_width)`, top first. It works
  below 2 m.
- `Loft(a, b, rows)` sweeps between two `(y, z)` points with
  `(t, front, back, half_width)` rows. `at(t, s, x)` finds a point on it.
- `ell`, `cone`, `tube`, `smin`, and `smax` come from `pp_people_base.py`.
- `painted(V, T, N, base, layers)` cuts the mesh along each layer's edge, so
  markings stay crisp. A layer is `(field, colour)` and its field is negative
  inside. `patches` makes irregular cow markings.
- `eye`, `spot`, `mouth`, `ears`, `tail`, and `hooves` add the usual parts.
  `hooves` makes cloven hooves. For a solid hoof or a paw, build your own with
  `sweep` or `blob` and `add` it with `rigid("HoofFL")` and its siblings.
- `sculpt` meshes an extra distance field. Pass `self.weights` to make it bend
  with the skin.

Skin weights are automatic. `solve_graze` finds the neck bend that puts the
muzzle on the grass. If it reports that the muzzle stops short, lengthen the
neck, lower the `Neck` joint, or adjust `graze_head`.

## Mesh contract

- One mesh, one skin, and one matte material with `COLOR_0` over
  `animal_coat.png`.
- Faces glTF `-Z` with hooves at `Y = 0`.
- 3,000 to 14,000 triangles, checked on export.
- Every bone rests unrotated. `BONES` in `pp_animals_base.py` and
  `ANIMAL_BONES` in `animal_rig.rs` must match: `Body`, `Belly`, `Neck`,
  `Neck2`, `Head`, `Jaw`, `EarL`, `EarR`, `Tail`, `Tail2`, `Tail3`, then
  `Leg`, `Shin`, and `Hoof` for `FL`, `FR`, `BL`, and `BR`.

A change to the bone list or to `Animal.fk` and `graze_pose` needs the same
change in `animal_rig.rs`.

## Behaviour

`Herd` is deterministic for a given seed.

- Animals spend most of their time grazing, tugging at the grass and chewing.
- Walks are short and usually lead ahead. An animal lifts its head before it
  sets off, eases into and out of its pace, and stops to graze when another
  animal is in the way. After grazing it may instead creep forward with its
  head down.
- An animal that has strayed tends to walk back toward its own kind. All cows
  count as one kind.
- The walk is a four-beat gait. A two-bone solve per leg keeps each hoof
  planted while it is on the ground.
- Idle animals look somewhere and hold that look. Within 24 m they watch the
  rider. A few curious grazers glance up when the rider is within 10 m.
- Tails swish, ears flick, and flanks breathe at their own intervals.

`Habits` in `animals.rs` tunes step height, bite rate, tail motion, breathing,
walk length, and herd pull per species. `PastureHerd` stands animals on the
drawn terrain and stops ticking beyond 115 m.
