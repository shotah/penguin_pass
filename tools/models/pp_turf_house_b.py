# SPDX-License-Identifier: CC0-1.0
"""Nordic turf-roof fjord cottage B (`pp_turf_house_b`) — taller gable & side woodshed.

Spec (`docs/courses/fjord-kit.md`):
- Role: Second turf-roof cottage with taller gable, offset chimney, side lean-to woodshed,
  and loft dormer, distinct from `pp_turf_house_a`.
- Target above-ground height: ~7.1 m ridge; footprint ~7.4 x 7.8 m.
- Buried stone plinth & descending doorway sub-stairs to Z = -1.40 m.
- Triangle budget: 2,800-5,200 tris.
- Reuses `stone_fjord_ashlar.png`, `plaster_fjord_lime.png`, `roof_turf_sod.png`,
  `wood_tar_timber.png`, `mat_forged_iron.png`, `street_lamp_glass.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_turf_house_b.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_turf_house_a as arch

ASSET_ID = "pp_turf_house_b"


def build_turf_house_b() -> bpy.types.Object:
    """Taller gabled Nordic fjord turf cottage with tar-timber upper story & side woodshed."""
    b = arch.ArchBuilder()
    foot_z = -1.40
    plinth_z = 0.76
    mid_z = 3.18
    eave_z = 4.05
    ridge_z = 6.72  # + thick turf slab -> ~7.25 m visual crest

    # Main cottage core (narrower X, deeper Y than house_a, plus east lean-to woodshed)
    x0, x1 = -2.85, 2.35
    y0, y1 = -2.75, 2.75

    # 1. Heavy battered ashlar plinth (-1.40 .. +0.76 m) + beveled cap
    b.add_box(x0 - 0.22, x1 + 0.22, y0 - 0.22, y1 + 0.22, foot_z, plinth_z - 0.12, arch.MAT_STONE, tint=(0.88, 0.91, 0.95), bevel=0.04)
    b.add_box(x0 - 0.26, x1 + 0.26, y0 - 0.26, y1 + 0.26, plinth_z - 0.12, plinth_z + 0.04, arch.MAT_STONE, tint=(0.94, 0.96, 0.98), bevel=0.03)

    # 2. Lower ashlar-and-limewash ground story + overhanging dark tar-timber loft story (classic Nordic loftbu!)
    b.add_box(x0, x1, y0, y1, plinth_z, mid_z, arch.MAT_PLASTER, tint=(0.94, 0.95, 0.96))
    # Corner quoins on lower story
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi in range(4):
                qz0 = plinth_z + qi * 0.54
                qz1 = min(qz0 + 0.48, mid_z - 0.08)
                qw_x = 0.42 if qi % 2 == 0 else 0.28
                qw_y = 0.28 if qi % 2 == 0 else 0.42
                qx0 = (x1 - qw_x + 0.05) if sx > 0 else (x0 - 0.05)
                qy0 = (y1 - qw_y + 0.05) if sy > 0 else (y0 - 0.05)
                b.add_box(qx0, qx0 + qw_x, qy0, qy0 + qw_y, qz0, qz1, arch.MAT_STONE, tint=(0.90, 0.92, 0.95), bevel=0.02)

    # Projecting tar-timber loft band & upper timber boarding (classic Norwegian stabbur/loft flare!)
    b.add_box(x0 - 0.16, x1 + 0.16, y0 - 0.16, y1 + 0.16, mid_z - 0.14, mid_z + 0.08, arch.MAT_TIMBER, tint=(0.82, 0.80, 0.78), bevel=0.02)
    b.add_box(x0 - 0.12, x1 + 0.12, y0 - 0.12, y1 + 0.12, mid_z + 0.06, eave_z, arch.MAT_TIMBER, tint=(0.86, 0.84, 0.82))
    # Vertical timber battens along loft walls for rich shadow relief
    for bx in (-2.4, -1.5, -0.6, 0.3, 1.2, 2.0):
        b.add_box(bx - 0.04, bx + 0.04, y1 + 0.09, y1 + 0.15, mid_z + 0.08, eave_z - 0.04, arch.MAT_TIMBER, tint=(0.78, 0.76, 0.74))
        b.add_box(bx - 0.04, bx + 0.04, y0 - 0.15, y0 - 0.09, mid_z + 0.08, eave_z - 0.04, arch.MAT_TIMBER, tint=(0.78, 0.76, 0.74))

    # 3. Tall tar-timber gable walls tucked inside the steep turf roof
    b.add_gable_wall_x(x0 - 0.12, x0 + 0.16, y0 - 0.12, y1 + 0.12, eave_z, ridge_z - 0.06, arch.MAT_TIMBER, tint=(0.86, 0.84, 0.82))
    b.add_gable_wall_x(x1 - 0.16, x1 + 0.12, y0 - 0.12, y1 + 0.12, eave_z, ridge_z - 0.06, arch.MAT_TIMBER, tint=(0.86, 0.84, 0.82))

    # 4. Steep thick Nordic turf-sod gable roof
    b.add_turf_gable_roof(
        x0=x0 - 0.72,
        x1=x1 + 0.72,
        y_half=y1 + 0.74,
        z_eave=eave_z - 0.14,
        z_ridge=ridge_z,
        slab_thick=0.38,
        timber_thick=0.14,
        ridge_along_x=True,
        n_segs=8,
    )

    # 5. Side east tar-timber lean-to woodshed & turf pent roof (asymmetric silhouette!)
    sx0, sx1 = x1 + 0.02, x1 + 1.48
    sy0, sy1 = -1.75, 1.55
    b.add_box(sx0 - 0.10, sx1 + 0.10, sy0 - 0.10, sy1 + 0.10, foot_z, plinth_z - 0.10, arch.MAT_STONE, tint=(0.86, 0.89, 0.92), bevel=0.03)
    # Corner timber posts + slatted wood walls + stacked firewood inside
    for py in (sy0 + 0.10, 0.0, sy1 - 0.10):
        b.add_box(sx1 - 0.18, sx1, py - 0.10, py + 0.10, plinth_z - 0.12, 2.75, arch.MAT_TIMBER, tint=(0.82, 0.80, 0.78))
    b.add_box(sx0, sx1 - 0.12, sy0, sy0 + 0.16, plinth_z - 0.10, 2.80, arch.MAT_TIMBER, tint=(0.84, 0.82, 0.80))
    b.add_box(sx0, sx1 - 0.12, sy1 - 0.16, sy1, plinth_z - 0.10, 2.80, arch.MAT_TIMBER, tint=(0.84, 0.82, 0.80))
    # Stacked split cordwood pile tucked under the lean-to
    b.add_box(sx0 + 0.12, sx1 - 0.28, sy0 + 0.22, sy1 - 0.22, plinth_z - 0.08, plinth_z + 1.15, arch.MAT_TIMBER, tint=(0.88, 0.80, 0.70), bevel=0.04)
    # Sloped lean-to turf pent roof
    b.add_beam(Vector((sx0 - 0.04, sy0 - 0.24, 3.22)), Vector((sx1 + 0.28, sy0 - 0.24, 2.66)), 0.16, 0.18, arch.MAT_TIMBER)
    b.add_beam(Vector((sx0 - 0.04, sy1 + 0.24, 3.22)), Vector((sx1 + 0.28, sy1 + 0.24, 2.66)), 0.16, 0.18, arch.MAT_TIMBER)
    for pi in range(5):
        py = sy0 - 0.16 + (sy1 - sy0 + 0.32) * (pi / 4.0)
        b.add_beam(Vector((sx0 - 0.04, py, 3.36)), Vector((sx1 + 0.28, py, 2.80)), 0.88, 0.28, arch.MAT_TURF, tint=(0.90, 0.96, 0.84))

    # 6. Offset tall stone chimney on the east-rear slope
    b.add_chimney(cx=1.05, cy=-0.95, z0=plinth_z, z1=ridge_z + 1.05, wx=1.02, wy=1.02)

    # 7. Front road-facing (+Y / glTF -Z) recessed Nordic timber door + sub-stairs to -1.40 m
    b.add_door_and_sub_stairs_y(
        cx=0.45,
        y_wall=y1,
        z_threshold=plinth_z,
        foot_z=foot_z,
        face_sign=1.0,
        door_w=1.20,
        door_h=2.14,
        door_tint=(0.74, 0.82, 0.86),  # Nordic painted slate-blue door
    )

    # 8. Windows: ground story + loft gable windows
    b.add_window_y(cx=-1.55, y_wall=y1, z_bot=plinth_z + 0.62, w=1.20, h=1.26, face_sign=1.0, shutter_tint=(0.88, 0.70, 0.62))
    b.add_window_y(cx=-1.20, y_wall=y0, z_bot=plinth_z + 0.62, w=1.18, h=1.24, face_sign=-1.0, shutter_tint=(0.88, 0.70, 0.62))
    b.add_window_y(cx=1.00, y_wall=y0, z_bot=plinth_z + 0.62, w=1.18, h=1.24, face_sign=-1.0, shutter_tint=(0.88, 0.70, 0.62))
    b.add_window_x(x_wall=x0, cy=0.25, z_bot=plinth_z + 0.62, w=1.16, h=1.24, face_sign=-1.0, shutter_tint=(0.88, 0.70, 0.62))
    # High gable attic windows
    b.add_window_x(x_wall=x0 - 0.12, cy=0.0, z_bot=eave_z + 0.42, w=0.92, h=1.04, face_sign=-1.0, shutter_tint=(0.74, 0.82, 0.86))
    b.add_window_x(x_wall=x1 + 0.12, cy=0.0, z_bot=eave_z + 0.42, w=0.92, h=1.04, face_sign=1.0, shutter_tint=(0.74, 0.82, 0.86))

    mats, _ = arch.default_fjord_materials()
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    obj = build_turf_house_b()
    _, tex_map = arch.default_fjord_materials()
    arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-1.40)
    print("PP_TURF_HOUSE_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
