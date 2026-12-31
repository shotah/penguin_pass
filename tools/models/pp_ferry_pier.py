# SPDX-License-Identifier: CC0-1.0
"""Nordic tar-timber ferry pier (`pp_ferry_pier`).

Spec (`docs/courses/fjord-kit.md`):
- Role: Heavy timber fjord ferry pier with iron-capped octagonal pilings,
  tidal cross-bracing, planked deck, wheel guards, iron mooring bollards,
  clustered fender dolphins, and harbour lamp post.
- Footprint: 16.0 x 4.4 m (extends along Blender +Y / glTF -Z into the fjord, or X-aligned).
- Height: deck at Z = +0.36 m, bollards/gantry/lantern up to +2.85 m.
- Buried pile toes plunging to Z = -4.40 m below the fjord waterline (`-2.20 m`).
- Triangle budget: 2,000-4,800 tris.
- Reuses `wood_tar_timber.png`, `stone_fjord_ashlar.png`, `mat_forged_iron.png`,
  `street_lamp_glass.png` strictly read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_ferry_pier.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_turf_house_a as arch

ASSET_ID = "pp_ferry_pier"


def build_ferry_pier() -> bpy.types.Object:
    """16.0 x 4.4 m heavy tar-timber fjord ferry pier with pilings to Z = -4.40 m."""
    b = arch.ArchBuilder()
    pile_bot = -4.40
    deck_z = 0.28
    # Pier runs lengthwise along Blender X (-8.0 .. +8.0 m = 16.0 m) and width Y (-2.2 .. +2.2 m = 4.4 m)
    x0, x1 = -8.00, 8.00
    y0, y1 = -2.20, 2.20

    # 1. Six pairs of heavy octagonal tar-timber pilings plunging to -4.40 m + cross-bracing wales!
    bents_x = [-7.2, -4.32, -1.44, 1.44, 4.32, 7.2]
    for bi, bx in enumerate(bents_x):
        for sy in (-1.0, 1.0):
            py = sy * 1.72
            # Main piling shaft (-4.40 .. +0.34 m) with wet-darkened waterline shading
            b.add_cylinder((bx, py), pile_bot, deck_z + 0.04, 0.22, 0.19, 8, arch.MAT_TIMBER, tint=(0.74, 0.74, 0.76))
            # Tall mooring king-post extension on alternate bents + iron cap
            if bi in (0, 2, 3, 5):
                post_top = 1.24 if bi in (0, 5) else 1.08
                b.add_cylinder((bx, sy * 2.02), pile_bot, post_top, 0.19, 0.17, 8, arch.MAT_TIMBER, tint=(0.82, 0.80, 0.78))
                b.add_cylinder((bx, sy * 2.02), post_top, post_top + 0.07, 0.19, 0.14, 8, arch.MAT_IRON, tint=(0.76, 0.78, 0.82))
        # Heavy transverse pile cap beam & tidal horizontal wale
        b.add_box(bx - 0.18, bx + 0.18, y0 + 0.06, y1 - 0.06, deck_z - 0.34, deck_z - 0.04, arch.MAT_TIMBER, tint=(0.82, 0.80, 0.78), bevel=0.02)
        b.add_box(bx - 0.10, bx + 0.10, -1.85, 1.85, -1.65, -1.42, arch.MAT_TIMBER, tint=(0.72, 0.74, 0.76))
        # Diagonal X-bracing timber struts between pilings
        b.add_beam(Vector((bx, -1.68, -1.55)), Vector((bx, 1.68, deck_z - 0.22)), 0.12, 0.14, arch.MAT_TIMBER, tint=(0.76, 0.76, 0.78))
        b.add_beam(Vector((bx, 1.68, -1.55)), Vector((bx, -1.68, deck_z - 0.22)), 0.12, 0.14, arch.MAT_TIMBER, tint=(0.76, 0.76, 0.78))

    # 2. Longitudinal timber stringers & continuous tidal rub-wales
    for sy in (-1.65, -0.55, 0.55, 1.65):
        b.add_box(x0 + 0.12, x1 - 0.12, sy - 0.11, sy + 0.11, deck_z - 0.26, deck_z - 0.02, arch.MAT_TIMBER, tint=(0.80, 0.78, 0.76))
    for sy in (-1.0, 1.0):
        b.add_box(x0, x1, sy * 2.14 - 0.09, sy * 2.14 + 0.09, deck_z - 0.22, deck_z + 0.08, arch.MAT_TIMBER, tint=(0.84, 0.82, 0.80), bevel=0.02)
        b.add_box(x0 + 0.20, x1 - 0.20, sy * 1.90 - 0.08, sy * 1.90 + 0.08, -1.62, -1.40, arch.MAT_TIMBER, tint=(0.72, 0.74, 0.76))

    # 3. Heavy beveled planked timber pier deck (individual transverse plank modules with subtle tone variation)
    n_planks = 32
    plank_w = (x1 - x0) / n_planks
    for pi in range(n_planks):
        px0 = x0 + pi * plank_w + 0.015
        px1 = x0 + (pi + 1) * plank_w - 0.015
        shade = 0.86 + 0.08 * ((pi * 37) % 5) / 4.0
        b.add_box(px0, px1, y0 + 0.06, y1 - 0.06, deck_z - 0.02, deck_z + 0.10, arch.MAT_TIMBER, tint=(shade, shade * 0.98, shade * 0.96), bevel=0.015)

    # Raised longitudinal wheel-guard kerbs along both pier edges
    for sy in (-1.0, 1.0):
        ky = sy * 1.94
        b.add_box(x0 + 0.10, x1 - 0.10, ky - 0.12, ky + 0.12, deck_z + 0.10, deck_z + 0.30, arch.MAT_TIMBER, tint=(0.88, 0.85, 0.82), bevel=0.025)

    # 4. Cast-iron twin-horn mooring bollards bolted along the pier edge
    for bx in (-6.0, -2.2, 2.2, 6.0):
        for sy in (-1.0, 1.0):
            by = sy * 1.88
            b.add_box(bx - 0.26, bx + 0.26, by - 0.16, by + 0.16, deck_z + 0.30, deck_z + 0.38, arch.MAT_IRON, tint=(0.76, 0.78, 0.82), bevel=0.015)
            b.add_cylinder((bx, by), deck_z + 0.36, deck_z + 0.72, 0.11, 0.10, 8, arch.MAT_IRON, tint=(0.78, 0.80, 0.84))
            b.add_cylinder((bx, by), deck_z + 0.70, deck_z + 0.80, 0.15, 0.14, 8, arch.MAT_IRON, tint=(0.82, 0.84, 0.88))

    # 5. Clustered 3-piling timber fender dolphin + iron banding at seaward pier head (+X)
    for dx, dy, h_top in ((8.24, -1.78, 1.85), (8.42, -1.42, 1.65), (8.16, 1.72, 1.85)):
        b.add_cylinder((dx, dy), pile_bot, h_top, 0.20, 0.17, 8, arch.MAT_TIMBER, tint=(0.80, 0.78, 0.76))
        b.add_cylinder((dx, dy), h_top - 0.35, h_top - 0.22, 0.20, 0.20, 8, arch.MAT_IRON, tint=(0.76, 0.78, 0.82))
        b.add_cylinder((dx, dy), h_top, h_top + 0.06, 0.18, 0.13, 8, arch.MAT_IRON, tint=(0.78, 0.80, 0.84))

    # 6. Nordic timber harbour lantern post at the pier head (+2.85 m high) for unmistakable quay silhouette!
    lx, ly = 7.25, 1.78
    b.add_box(lx - 0.12, lx + 0.12, ly - 0.12, ly + 0.12, deck_z + 0.10, 2.75, arch.MAT_TIMBER, tint=(0.84, 0.82, 0.80), bevel=0.02)
    b.add_beam(Vector((lx, ly, 2.38)), Vector((lx - 0.65, ly, 2.66)), 0.09, 0.11, arch.MAT_IRON, tint=(0.78, 0.80, 0.84))
    b.add_box(lx - 0.78, lx - 0.44, ly - 0.16, ly + 0.16, 2.26, 2.62, arch.MAT_GLASS, tint=(0.98, 0.90, 0.74))
    b.add_box(lx - 0.84, lx - 0.38, ly - 0.22, ly + 0.22, 2.62, 2.82, arch.MAT_IRON, tint=(0.78, 0.80, 0.84), bevel=0.03)

    # Stone quay abutment collar at the landward (-X) end
    b.add_box(x0 - 0.35, x0 + 0.45, y0 - 0.12, y1 + 0.12, pile_bot, deck_z + 0.04, arch.MAT_STONE, tint=(0.88, 0.91, 0.94), bevel=0.03)

    mats, _ = arch.default_fjord_materials()
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    obj = build_ferry_pier()
    _, tex_map = arch.default_fjord_materials()
    arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-4.40)
    print("PP_FERRY_PIER_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
