# SPDX-License-Identifier: CC0-1.0
"""Working mole-head harbour beacon (`pp_harbour_beacon`).

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. Short, sturdy,
utilitarian mole-head navigation light — explicitly distinct from Tidewater's
tall coastal lighthouse (`pp_lighthouse`) and Fjord's taller daymark light
(`pp_harbour_light`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Target above-ground height: 9.60 m to the lamp-house ventilator cap (< 11.0 m).
- Footprint radius <= 3.40 m including the cantilevered iron gallery.
- Buried battered quay-stone footing and entrance sub-stairs close at Z = -1.40 m
  (`origin_at_base: false`, `lift_m: 0.0`).
- Triangle budget: 2,800-3,800 tris, 0 inverted shells, linear COLOR_0 >= 0.27.
- Reuses `stone_harbour_quay.png`, `stone_harbour_brick.png`,
  `wood_harbour_timber.png`, `mat_forged_iron.png`, and `glass_harbour_lamp.png`
  read-only. Authors no new textures.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_harbour_beacon.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_turf_house_a as arch

ASSET_ID = "pp_harbour_beacon"
FOOT_Z = -1.40
HEIGHT_M = 9.60

TEX_QUAY = "stone_harbour_quay.png"
TEX_BRICK = "stone_harbour_brick.png"
TEX_TIMBER = "wood_harbour_timber.png"
TEX_IRON = "mat_forged_iron.png"
TEX_LAMP = "glass_harbour_lamp.png"

MAT_QUAY = 0
MAT_BRICK = 1
MAT_TIMBER = 2
MAT_IRON = 3
MAT_LAMP = 4


def octagon_xy(radius: float, rot_rad: float = math.pi / 8.0) -> list[tuple[float, float]]:
    return [
        (
            radius * math.cos(rot_rad + i * math.tau / 8.0),
            radius * math.sin(rot_rad + i * math.tau / 8.0),
        )
        for i in range(8)
    ]


def build_harbour_beacon() -> bpy.types.Object:
    """9.60 m working mole-head harbour beacon with buried quay-stone footing (-1.40 m)."""
    b = arch.ArchBuilder()

    plinth_top = 1.65
    shaft_top = 6.32
    gallery_z = 6.66
    lantern_top = 8.42
    dome_top = 9.20

    # 1. Heavy battered octagonal quay-stone footing (-1.40 .. +1.65 m)
    b.add_prism(
        octagon_xy(2.26),
        FOOT_Z,
        0.15,
        MAT_QUAY,
        tint=(0.82, 0.84, 0.86),
        taper_top=0.95,
        smooth_sides=False,
    )
    b.add_prism(
        octagon_xy(2.14),
        0.12,
        plinth_top - 0.16,
        MAT_QUAY,
        tint=(0.88, 0.89, 0.90),
        taper_top=0.90,
        smooth_sides=False,
    )
    # Chamfered granite coping ring
    b.add_prism(
        octagon_xy(2.02),
        plinth_top - 0.18,
        plinth_top + 0.08,
        MAT_QUAY,
        tint=(0.94, 0.94, 0.95),
        taper_top=0.96,
        smooth_sides=False,
    )
    # 8 quay-stone corner buttress piers gripping the foundation down to -1.40 m
    for i in range(8):
        a = i * math.tau / 8.0
        ca, sa = math.cos(a), math.sin(a)
        b.add_box(
            ca * 2.02 - 0.18,
            ca * 2.02 + 0.18,
            sa * 2.02 - 0.18,
            sa * 2.02 + 0.18,
            FOOT_Z,
            1.48,
            MAT_QUAY,
            tint=(0.86, 0.87, 0.89),
            bevel=0.03,
        )

    # 2. Short sturdy utilitarian harbour-brick & stone shaft (1.65 .. 6.32 m)
    # Lower dressed-stone waist + warm harbour brick upper drum with iron tie bands
    b.add_prism(
        octagon_xy(1.80),
        plinth_top + 0.05,
        3.55,
        MAT_QUAY,
        tint=(0.92, 0.91, 0.89),
        taper_top=0.91,
        smooth_sides=False,
    )
    b.add_prism(
        octagon_xy(1.64),
        3.52,
        5.85,
        MAT_BRICK,
        tint=(0.94, 0.88, 0.85),
        taper_top=0.92,
        smooth_sides=False,
    )
    # Upper quay-stone collar below the gallery corbel
    b.add_prism(
        octagon_xy(1.52),
        5.82,
        shaft_top,
        MAT_QUAY,
        tint=(0.94, 0.93, 0.91),
        taper_top=1.08,
        smooth_sides=False,
    )

    # Three heavy forged-iron hoop tie-bands clamping the working shaft
    for bz, br in ((3.54, 1.67), (4.72, 1.60), (5.84, 1.54)):
        b.add_prism(
            octagon_xy(br),
            bz - 0.06,
            bz + 0.06,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
            taper_top=1.0,
            smooth_sides=False,
        )

    # Recessed utilitarian slit windows with forged-iron frames
    for wz, ang in ((3.95, 0.0), (4.95, math.pi * 0.5), (4.95, -math.pi * 0.5)):
        wx = math.cos(ang) * 1.54
        wy = math.sin(ang) * 1.54
        b.add_box(
            wx - 0.20,
            wx + 0.20,
            wy - 0.20,
            wy + 0.20,
            wz,
            wz + 0.78,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )
        b.add_box(
            wx - 0.12,
            wx + 0.12,
            wy - 0.22,
            wy + 0.22,
            wz + 0.08,
            wz + 0.70,
            MAT_LAMP,
            tint=(0.92, 0.88, 0.76),
        )

    # 3. Cantilevered walk gallery deck, 8 iron brackets & balustrade (6.30 .. 7.72 m)
    b.add_prism(
        octagon_xy(1.66),
        shaft_top - 0.02,
        gallery_z - 0.14,
        MAT_QUAY,
        tint=(0.92, 0.92, 0.93),
        taper_top=1.22,
        smooth_sides=False,
    )
    b.add_prism(
        octagon_xy(2.08),
        gallery_z - 0.16,
        gallery_z + 0.08,
        MAT_IRON,
        tint=(0.78, 0.80, 0.84),
        taper_top=1.04,
        smooth_sides=False,
    )
    for i in range(8):
        a = i * math.tau / 8.0
        ca, sa = math.cos(a), math.sin(a)
        b.add_beam(
            Vector((ca * 1.46, sa * 1.46, 5.88)),
            Vector((ca * 2.08, sa * 2.08, gallery_z - 0.10)),
            0.10,
            0.12,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )

    # 16 gallery iron stanchions + twin horizontal rails
    n_posts = 16
    rail_r = 2.06
    for i in range(n_posts):
        a0 = (i / n_posts) * math.tau
        a1 = ((i + 1) / n_posts) * math.tau
        p0 = Vector((math.cos(a0) * rail_r, math.sin(a0) * rail_r, gallery_z + 0.06))
        p1 = Vector((math.cos(a1) * rail_r, math.sin(a1) * rail_r, gallery_z + 0.06))
        b.add_cylinder(
            (p0.x, p0.y),
            gallery_z + 0.05,
            gallery_z + 1.04,
            0.036,
            0.032,
            6,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )
        b.add_beam(
            p0 + Vector((0, 0, 0.48)),
            p1 + Vector((0, 0, 0.48)),
            0.042,
            0.042,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )
        b.add_beam(
            p0 + Vector((0, 0, 0.96)),
            p1 + Vector((0, 0, 0.96)),
            0.055,
            0.055,
            MAT_IRON,
            tint=(0.80, 0.82, 0.86),
        )

    # Exterior forged-iron access ladder running up the -Y rear face to the gallery
    lad_y = -1.78
    for lx in (-0.22, 0.22):
        b.add_beam(
            Vector((lx, lad_y - 0.14, 1.55)),
            Vector((lx, lad_y + 0.06, gallery_z + 0.05)),
            0.05,
            0.05,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )
    for rung_i in range(12):
        rz = 1.88 + rung_i * 0.41
        ry = lad_y - 0.14 + 0.20 * ((rz - 1.55) / (gallery_z - 1.50))
        b.add_beam(
            Vector((-0.22, ry, rz)),
            Vector((0.22, ry, rz)),
            0.035,
            0.035,
            MAT_IRON,
            tint=(0.78, 0.80, 0.84),
        )

    # 4. Glazed octagonal lantern room with sturdy forged-iron murette & mullions
    b.add_prism(
        octagon_xy(1.38),
        gallery_z + 0.06,
        gallery_z + 0.50,
        MAT_IRON,
        tint=(0.76, 0.78, 0.82),
        taper_top=0.98,
        smooth_sides=False,
    )
    b.add_prism(
        octagon_xy(1.24),
        gallery_z + 0.48,
        lantern_top,
        MAT_LAMP,
        tint=(1.0, 0.97, 0.88),
        taper_top=1.0,
        smooth_sides=False,
    )
    # 8 forged-iron corner mullions + mid glazing band
    for i in range(8):
        a = math.pi / 8.0 + i * math.tau / 8.0
        b.add_cylinder(
            (math.cos(a) * 1.28, math.sin(a) * 1.28),
            gallery_z + 0.48,
            lantern_top + 0.06,
            0.058,
            0.058,
            6,
            MAT_IRON,
            tint=(0.76, 0.78, 0.82),
        )
    b.add_prism(
        octagon_xy(1.31),
        gallery_z + 1.12,
        gallery_z + 1.20,
        MAT_IRON,
        tint=(0.78, 0.80, 0.84),
        taper_top=1.0,
        smooth_sides=False,
    )

    # 5. Utilitarian iron cap roof + ventilator cowl + short finial (exact +9.60 m)
    b.add_prism(
        octagon_xy(1.48),
        lantern_top - 0.04,
        lantern_top + 0.14,
        MAT_IRON,
        tint=(0.76, 0.78, 0.82),
        taper_top=1.04,
        smooth_sides=False,
    )
    b.add_cylinder(
        (0.0, 0.0),
        lantern_top + 0.12,
        lantern_top + 0.46,
        1.42,
        0.96,
        12,
        MAT_IRON,
        tint=(0.82, 0.78, 0.74),
    )
    b.add_cylinder(
        (0.0, 0.0),
        lantern_top + 0.44,
        dome_top,
        0.96,
        0.26,
        12,
        MAT_IRON,
        tint=(0.82, 0.78, 0.74),
    )
    # Ventilator ball + short storm finial reaching exactly +9.60 m
    b.add_cylinder(
        (0.0, 0.0),
        dome_top - 0.04,
        dome_top + 0.24,
        0.26,
        0.20,
        10,
        MAT_IRON,
        tint=(0.86, 0.84, 0.78),
    )
    b.add_cylinder(
        (0.0, 0.0),
        dome_top + 0.22,
        HEIGHT_M,
        0.045,
        0.018,
        6,
        MAT_IRON,
        tint=(0.80, 0.82, 0.86),
    )

    # 6. Recessed timber service door facing +Y (glTF -Z) + buried sub-stairs to -1.40 m
    y_door = 1.88
    b.add_box(
        -0.62,
        0.62,
        y_door - 0.34,
        y_door + 0.18,
        FOOT_Z,
        2.58,
        MAT_QUAY,
        tint=(0.90, 0.91, 0.93),
        bevel=0.03,
    )
    b.add_box(
        -0.46,
        0.46,
        y_door + 0.12,
        y_door + 0.22,
        0.44,
        2.32,
        MAT_TIMBER,
        tint=(0.86, 0.76, 0.66),
    )
    for hz in (0.86, 1.92):
        b.add_box(-0.42, 0.38, y_door + 0.20, y_door + 0.25, hz - 0.04, hz + 0.04, MAT_IRON)

    # Stone stoop + 8 descending sub-stairs all the way down to -1.40 m
    b.add_box(
        -0.78,
        0.78,
        y_door + 0.12,
        y_door + 0.82,
        FOOT_Z,
        0.44,
        MAT_QUAY,
        tint=(0.90, 0.91, 0.93),
        bevel=0.02,
    )
    n_steps = 8
    for si in range(n_steps):
        sz = 0.44 - (si + 1) * ((0.44 - FOOT_Z) / n_steps)
        if sz <= FOOT_Z + 0.04:
            continue
        sy0 = y_door + 0.82 + si * 0.26
        b.add_box(
            -0.62,
            0.62,
            sy0,
            sy0 + 0.26,
            FOOT_Z,
            sz,
            MAT_QUAY,
            tint=(0.88, 0.89, 0.91),
            bevel=0.015,
        )

    mats = [
        arch.make_pbr_mat("Harbour_Quay", TEX_QUAY, roughness=0.82),
        arch.make_pbr_mat("Harbour_Brick", TEX_BRICK, roughness=0.86),
        arch.make_pbr_mat("Harbour_Timber", TEX_TIMBER, roughness=0.78),
        arch.make_pbr_mat("Harbour_Iron", TEX_IRON, roughness=0.46, metallic=0.74),
        arch.make_pbr_mat("Harbour_Lamp", TEX_LAMP, roughness=0.18),
    ]
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for fname in (TEX_QUAY, TEX_BRICK, TEX_TIMBER, TEX_IRON, TEX_LAMP):
        path = os.path.join(arch.TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing reused texture {path}")
    obj = build_harbour_beacon()
    tex_map = {
        "quay": TEX_QUAY,
        "brick": TEX_BRICK,
        "timber": TEX_TIMBER,
        "iron": TEX_IRON,
        "lamp": TEX_LAMP,
    }
    stats = arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=FOOT_Z)
    assert stats["height_m"] <= 11.4, f"beacon too tall: {stats['height_m']}"
    print("PP_HARBOUR_BEACON_OK", json.dumps(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
