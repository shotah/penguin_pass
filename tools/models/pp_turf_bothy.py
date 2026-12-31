# SPDX-License-Identifier: CC0-1.0
"""High-shelf fjord crest turf bothy (`pp_turf_bothy`).

Spec (`docs/courses/fjord-kit.md`):
- Role: Iconic high-shelf crest shelter bothy on the fjord overlook (replaces alpine `pp_hut`).
- Target above-ground height: ~5.2 m ridge; footprint ~6.4 x 5.2 m.
- Buried heavy dry-stone windward plinth & descending doorway sub-stairs to Z = -1.40 m.
- Triangle budget: 2,400-4,800 tris.
- Distinct storm-hunkered silhouette: thick ashlar dry-stone walls, deep sweeping mossy turf
  roof anchored against fjord gales by heavy stone roof tie-weights along both eaves,
  squat windward chimney, sheltered timber bench & iron lantern.
- Reuses `stone_fjord_ashlar.png`, `plaster_fjord_lime.png`, `roof_turf_sod.png`,
  `wood_tar_timber.png`, `mat_forged_iron.png`, `street_lamp_glass.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_turf_bothy.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_turf_house_a as arch

ASSET_ID = "pp_turf_bothy"


def build_turf_bothy() -> bpy.types.Object:
    """Wind-hunkered Nordic stone-and-turf mountain bothy (+5.2 m ridge, -1.40 m plinth & sub-stairs)."""
    b = arch.ArchBuilder()
    foot_z = -1.40
    plinth_z = 0.62
    eave_z = 2.68
    ridge_z = 4.72  # + thick turf roof & ridge cap -> ~5.22 m visual crest

    x0, x1 = -2.65, 2.65
    y0, y1 = -2.00, 2.00

    # 1. Heavy windward battered fjord-stone foundation plinth (-1.40 .. +0.62 m)
    b.add_box(x0 - 0.28, x1 + 0.28, y0 - 0.28, y1 + 0.28, foot_z, plinth_z - 0.08, arch.MAT_STONE, tint=(0.86, 0.90, 0.94), bevel=0.05)
    b.add_box(x0 - 0.32, x1 + 0.32, y0 - 0.32, y1 + 0.32, plinth_z - 0.08, plinth_z + 0.06, arch.MAT_STONE, tint=(0.92, 0.95, 0.98), bevel=0.03)

    # 2. Thick solid ashlar stone walls all around (built for 318 m fjord ridge gales!)
    b.add_box(x0, x1, y0, y1, plinth_z, eave_z, arch.MAT_STONE, tint=(0.91, 0.93, 0.96), bevel=0.03)
    # Stone gables tucked neatly inside the turf roof slab
    b.add_gable_wall_x(x0, x0 + 0.34, y0, y1, eave_z, ridge_z - 0.06, arch.MAT_STONE, tint=(0.90, 0.93, 0.96))
    b.add_gable_wall_x(x1 - 0.34, x1, y0, y1, eave_z, ridge_z - 0.06, arch.MAT_STONE, tint=(0.90, 0.93, 0.96))

    # Heavy buttress piers bracing the windward (-Y) wall against fjord gales
    for bx in (-2.05, 0.0, 2.05):
        b.add_box(bx - 0.28, bx + 0.28, y0 - 0.42, y0 + 0.04, foot_z, eave_z - 0.38, arch.MAT_STONE, tint=(0.88, 0.91, 0.95), bevel=0.04)

    # 3. Thick sweeping green TURF SOD ROOF with deep overhangs & retaining logs
    b.add_turf_gable_roof(
        x0=x0 - 0.62,
        x1=x1 + 0.62,
        y_half=y1 + 0.64,
        z_eave=eave_z - 0.14,
        z_ridge=ridge_z,
        slab_thick=0.40,
        timber_thick=0.14,
        ridge_along_x=True,
        n_segs=7,
    )

    # Signature coastal gale anchor tie-stones weighing down both turf eaves!
    for sign in (-1.0, 1.0):
        for sx in (-2.4, -1.2, 0.0, 1.2, 2.4):
            b.add_box(sx - 0.18, sx + 0.18, sign * (y1 + 0.36) - 0.15, sign * (y1 + 0.36) + 0.15, eave_z + 0.24, eave_z + 0.56, arch.MAT_STONE, tint=(0.84, 0.88, 0.92), bevel=0.06)

    # 4. Squat gale-proof stone chimney on the west end
    b.add_chimney(cx=-1.75, cy=-0.35, z0=plinth_z, z1=ridge_z + 0.95, wx=1.08, wy=1.08)

    # 5. Sheltered road-facing (+Y / glTF -Z) recessed timber door + storm hood + sub-stairs to -1.40 m!
    b.add_door_and_sub_stairs_y(
        cx=-0.65,
        y_wall=y1,
        z_threshold=plinth_z,
        foot_z=foot_z,
        face_sign=1.0,
        door_w=1.14,
        door_h=1.98,
        door_tint=(0.88, 0.66, 0.58),  # Warm ochre-red shelter beacon door
    )

    # 6. Small recessed storm-shuttered windows
    b.add_window_y(cx=1.35, y_wall=y1, z_bot=plinth_z + 0.68, w=0.96, h=1.02, face_sign=1.0, shutter_tint=(0.86, 0.68, 0.60))
    b.add_window_x(x_wall=x1, cy=0.0, z_bot=plinth_z + 0.68, w=0.92, h=0.98, face_sign=1.0, shutter_tint=(0.86, 0.68, 0.60))
    b.add_window_x(x_wall=x0, cy=0.15, z_bot=plinth_z + 0.68, w=0.86, h=0.92, face_sign=-1.0, shutter_tint=(0.86, 0.68, 0.60))

    # 7. Cyclist rest bench & stone trail cairn right beside the front shelter wall (+Y)
    b.add_box(0.75, 2.35, y1 + 0.28, y1 + 0.78, plinth_z + 0.42, plinth_z + 0.52, arch.MAT_TIMBER, tint=(0.88, 0.84, 0.78), bevel=0.02)
    b.add_box(0.86, 1.04, y1 + 0.34, y1 + 0.72, foot_z, plinth_z + 0.44, arch.MAT_STONE, tint=(0.86, 0.89, 0.92), bevel=0.02)
    b.add_box(2.06, 2.24, y1 + 0.34, y1 + 0.72, foot_z, plinth_z + 0.44, arch.MAT_STONE, tint=(0.86, 0.89, 0.92), bevel=0.02)

    # Iron ridge storm lantern by the door
    b.add_box(0.14, 0.32, y1, y1 + 0.24, plinth_z + 1.66, plinth_z + 1.74, arch.MAT_IRON)
    b.add_box(0.16, 0.30, y1 + 0.14, y1 + 0.30, plinth_z + 1.38, plinth_z + 1.68, arch.MAT_GLASS, tint=(0.98, 0.90, 0.74))

    mats, _ = arch.default_fjord_materials()
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    obj = build_turf_bothy()
    _, tex_map = arch.default_fjord_materials()
    arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-1.40)
    print("PP_TURF_BOTHY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
